import asyncio
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.db.models import AuditLog, Order, OrderStatus, PaymentEvent, Ticket
from app.db.session import SessionLocal
from app.services.orders import release_expired_orders
from tests.helpers import available, order_status, place_order, send_webhook


async def _pending_order(client, make_user, make_event_on_sale, qty: int = 2):
    sale = await make_event_on_sale((10, "500", 4))
    user = await make_user()
    r = await place_order(client, user.headers, sale.event.id, [(sale.ticket_types[0].id, qty)])
    return r.json(), user, sale.ticket_types[0]


async def _count(model, *where) -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


async def _expire_now(order_id: int) -> None:
    async with SessionLocal() as db:
        await db.execute(
            update(Order)
            .where(Order.id == order_id)
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()


async def test_bad_signature_rejected(client: AsyncClient, make_user, make_event_on_sale):
    order, _, _ = await _pending_order(client, make_user, make_event_on_sale)
    payload = {"event_id": "evt_1", "order_id": order["id"], "status": "succeeded"}

    r = await send_webhook(client, payload, signature="deadbeef")

    assert r.status_code == 401
    assert await order_status(order["id"]) == "PENDING"


async def test_payment_marks_paid_and_issues_tickets(
    client: AsyncClient, make_user, make_event_on_sale
):
    order, user, _ = await _pending_order(client, make_user, make_event_on_sale, qty=3)

    r = await send_webhook(
        client, {"event_id": "evt_1", "order_id": order["id"], "status": "succeeded"}
    )

    assert r.status_code == 200
    assert r.json() == {"result": "PROCESSED"}
    assert await order_status(order["id"]) == "PAID"
    tickets = (
        await client.get(f"/api/v1/orders/{order['id']}/tickets", headers=user.headers)
    ).json()
    assert len(tickets) == 3
    assert len({t["ticket_code"] for t in tickets}) == 3


async def test_duplicate_webhook_is_processed_once(
    client: AsyncClient, make_user, make_event_on_sale
):
    order, _, _ = await _pending_order(client, make_user, make_event_on_sale, qty=2)
    payload = {"event_id": "evt_dup", "order_id": order["id"], "status": "succeeded"}

    first = await send_webhook(client, payload)
    second = await send_webhook(client, payload)

    assert first.json() == {"result": "PROCESSED"}
    assert second.status_code == 200
    assert second.json() == {"result": "duplicate"}
    assert await _count(Ticket) == 2
    assert await _count(PaymentEvent) == 1


async def test_concurrent_duplicate_webhooks(client: AsyncClient, make_user, make_event_on_sale):
    """金流商同時重送 10 次同一事件：只處理一次、只發一組票。"""
    order, _, _ = await _pending_order(client, make_user, make_event_on_sale, qty=2)
    payload = {"event_id": "evt_burst", "order_id": order["id"], "status": "succeeded"}

    responses = await asyncio.gather(*(send_webhook(client, payload) for _ in range(10)))

    results = [r.json()["result"] for r in responses]
    assert results.count("PROCESSED") == 1
    assert results.count("duplicate") == 9
    assert await _count(Ticket) == 2


async def test_payment_after_expiry_needs_refund(
    client: AsyncClient, make_user, make_event_on_sale
):
    order, _, tt = await _pending_order(client, make_user, make_event_on_sale, qty=2)
    await _expire_now(order["id"])
    async with SessionLocal() as db:
        assert await release_expired_orders(db) == [order["id"]]
    assert await available(tt.id) == 10  # 庫存已釋放

    r = await send_webhook(
        client, {"event_id": "evt_late", "order_id": order["id"], "status": "succeeded"}
    )

    assert r.json() == {"result": "NEEDS_REFUND"}
    assert await order_status(order["id"]) == "EXPIRED"
    assert await _count(Ticket) == 0
    assert await _count(AuditLog, AuditLog.action == "payment.needs_refund") == 1


# ------------------------------------------------------------------ 逾時釋放


async def test_release_expired_orders_restores_stock(
    client: AsyncClient, make_user, make_event_on_sale
):
    order, _, tt = await _pending_order(client, make_user, make_event_on_sale, qty=3)
    assert await available(tt.id) == 7

    async with SessionLocal() as db:
        assert await release_expired_orders(db) == []  # 還沒過期 → 不動
    await _expire_now(order["id"])
    async with SessionLocal() as db:
        assert await release_expired_orders(db) == [order["id"]]
    async with SessionLocal() as db:
        assert await release_expired_orders(db) == []  # 已 EXPIRED → 不會再處理第二次

    assert await order_status(order["id"]) == "EXPIRED"
    assert await available(tt.id) == 10
    assert await _count(AuditLog, AuditLog.action == "order.expired") == 1


async def test_paid_orders_are_never_released(client: AsyncClient, make_user, make_event_on_sale):
    order, _, tt = await _pending_order(client, make_user, make_event_on_sale, qty=2)
    await send_webhook(
        client, {"event_id": "evt_p", "order_id": order["id"], "status": "succeeded"}
    )
    await _expire_now(order["id"])

    async with SessionLocal() as db:
        assert await release_expired_orders(db) == []
    assert await available(tt.id) == 8


async def test_release_skips_order_locked_by_payment(
    client: AsyncClient, make_user, make_event_on_sale
):
    """付款中的訂單（被 webhook 鎖住）會被排程跳過，而不是兩邊互等或重複處理。"""
    order, _, tt = await _pending_order(client, make_user, make_event_on_sale)
    await _expire_now(order["id"])

    async with SessionLocal() as payment_tx:
        # 模擬 webhook 正在處理：鎖住訂單列、尚未 commit
        await payment_tx.execute(select(Order).where(Order.id == order["id"]).with_for_update())
        async with SessionLocal() as job:
            assert await release_expired_orders(job) == []  # SKIP LOCKED → 跳過
        await payment_tx.execute(
            update(Order).where(Order.id == order["id"]).values(status=OrderStatus.PAID)
        )
        await payment_tx.commit()

    async with SessionLocal() as job:
        assert await release_expired_orders(job) == []  # 已付款 → 永遠不會被釋放
    assert await available(tt.id) == 8
