"""Demo 模擬付款：只在 DEMO_PAYMENTS_ENABLED=true 時開放，且走和金流 webhook 相同的處理函式。"""

from collections.abc import Iterator

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.models import PaymentEvent, Ticket
from app.db.session import SessionLocal
from tests.helpers import order_status, send_webhook
from tests.test_payments import _expire_now, _pending_order


@pytest.fixture
def demo_enabled(monkeypatch) -> Iterator[None]:
    monkeypatch.setattr(get_settings(), "demo_payments_enabled", True)
    yield


async def _count(model) -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(model))


def _pay(client: AsyncClient, order_id: int, headers):
    return client.post(f"/api/v1/orders/{order_id}/demo-pay", headers=headers)


async def test_disabled_by_default(client: AsyncClient, make_user, make_event_on_sale):
    assert get_settings().demo_payments_enabled is False
    order, user, _ = await _pending_order(client, make_user, make_event_on_sale)

    r = await _pay(client, order["id"], user.headers)

    assert r.status_code == 404
    assert await order_status(order["id"]) == "PENDING"


async def test_owner_can_pay_and_gets_tickets(
    client: AsyncClient, make_user, make_event_on_sale, demo_enabled
):
    order, user, _ = await _pending_order(client, make_user, make_event_on_sale, qty=2)

    r = await _pay(client, order["id"], user.headers)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["result"] == "PROCESSED"
    assert body["order"]["status"] == "PAID"
    tickets = (
        await client.get(f"/api/v1/orders/{order['id']}/tickets", headers=user.headers)
    ).json()
    assert len(tickets) == 2
    async with SessionLocal() as db:
        event = await db.scalar(select(PaymentEvent))
    assert event.external_event_id == f"demo-order-{order['id']}"  # 和 webhook 共用去重表


async def test_double_click_pays_once(
    client: AsyncClient, make_user, make_event_on_sale, demo_enabled
):
    order, user, _ = await _pending_order(client, make_user, make_event_on_sale, qty=2)

    first = await _pay(client, order["id"], user.headers)
    second = await _pay(client, order["id"], user.headers)

    assert first.json()["result"] == "PROCESSED"
    assert second.status_code == 200
    assert second.json()["result"] == "duplicate"
    assert await _count(Ticket) == 2
    assert await _count(PaymentEvent) == 1


async def test_other_users_order_is_hidden(
    client: AsyncClient, make_user, make_event_on_sale, demo_enabled
):
    order, _, _ = await _pending_order(client, make_user, make_event_on_sale)
    stranger = await make_user()

    r = await _pay(client, order["id"], stranger.headers)

    assert r.status_code == 404
    assert await order_status(order["id"]) == "PENDING"


async def test_requires_login(client: AsyncClient, make_user, make_event_on_sale, demo_enabled):
    order, _, _ = await _pending_order(client, make_user, make_event_on_sale)
    assert (await client.post(f"/api/v1/orders/{order['id']}/demo-pay")).status_code == 401


async def test_expired_order_cannot_be_paid(
    client: AsyncClient, make_user, make_event_on_sale, demo_enabled
):
    from app.services.orders import release_expired_orders

    order, user, _ = await _pending_order(client, make_user, make_event_on_sale)
    await _expire_now(order["id"])
    async with SessionLocal() as db:
        await release_expired_orders(db)

    r = await _pay(client, order["id"], user.headers)

    assert r.status_code == 409
    assert await _count(Ticket) == 0


async def test_already_paid_by_webhook_issues_no_extra_tickets(
    client: AsyncClient, make_user, make_event_on_sale, demo_enabled
):
    order, user, _ = await _pending_order(client, make_user, make_event_on_sale, qty=1)
    await send_webhook(
        client, {"event_id": "evt_1", "order_id": order["id"], "status": "succeeded"}
    )

    r = await _pay(client, order["id"], user.headers)

    assert r.json()["result"] == "IGNORED"
    assert await _count(Ticket) == 1
