import asyncio

from httpx import AsyncClient
from sqlalchemy import func, select

from app.db.models import EventStatus, Order, UserRole
from app.db.session import SessionLocal
from tests.helpers import available, new_key, place_order


async def test_create_order_reserves_stock(client: AsyncClient, make_user, make_event_on_sale):
    sale = await make_event_on_sale((10, "1500", 4), (5, "3000", 2))
    vip, ga = sale.ticket_types
    user = await make_user()

    r = await place_order(client, user.headers, sale.event.id, [(vip.id, 2), (ga.id, 1)])

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "PENDING"
    assert body["total_amount"] == "6000.00"  # 1500*2 + 3000*1
    assert await available(vip.id) == 8
    assert await available(ga.id) == 4


async def test_sold_out_returns_409_and_rolls_back_everything(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((10, "100", 10), (1, "100", 10))
    plenty, scarce = sale.ticket_types
    user = await make_user()

    # 第一個票種夠、第二個不夠 → 整筆失敗，第一個票種也不能被扣
    r = await place_order(client, user.headers, sale.event.id, [(plenty.id, 3), (scarce.id, 2)])

    assert r.status_code == 409
    assert await available(plenty.id) == 10
    assert await available(scarce.id) == 1


async def test_idempotency_key_replays_same_order(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((10, "100", 4))
    tt = sale.ticket_types[0]
    user = await make_user()
    key = new_key()

    first = await place_order(client, user.headers, sale.event.id, [(tt.id, 2)], key=key)
    retry = await place_order(client, user.headers, sale.event.id, [(tt.id, 2)], key=key)

    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert retry.json()["id"] == first.json()["id"]
    assert await available(tt.id) == 8  # 只扣一次


async def test_idempotency_key_with_different_payload_rejected(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((10, "100", 4))
    tt = sale.ticket_types[0]
    user = await make_user()
    key = new_key()

    await place_order(client, user.headers, sale.event.id, [(tt.id, 1)], key=key)
    r = await place_order(client, user.headers, sale.event.id, [(tt.id, 3)], key=key)

    assert r.status_code == 422
    assert await available(tt.id) == 9


async def test_same_key_from_different_users_does_not_collide(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((10, "100", 4))
    tt = sale.ticket_types[0]
    a, b = await make_user(), await make_user()
    key = new_key()

    ra = await place_order(client, a.headers, sale.event.id, [(tt.id, 1)], key=key)
    rb = await place_order(client, b.headers, sale.event.id, [(tt.id, 1)], key=key)

    assert ra.status_code == rb.status_code == 201
    assert ra.json()["id"] != rb.json()["id"]


async def test_max_per_user_counts_previous_orders(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((100, "100", 4))
    tt = sale.ticket_types[0]
    user = await make_user()

    assert (await place_order(client, user.headers, sale.event.id, [(tt.id, 3)])).status_code == 201
    r = await place_order(client, user.headers, sale.event.id, [(tt.id, 2)])

    assert r.status_code == 409
    assert r.json()["error"]["details"]["already_bought"] == 3


async def test_cannot_buy_from_unpublished_event(
    client: AsyncClient, make_user, make_event_on_sale
):
    sale = await make_event_on_sale((10, "100", 4), status=EventStatus.DRAFT)
    user = await make_user()
    r = await place_order(client, user.headers, sale.event.id, [(sale.ticket_types[0].id, 1)])
    assert r.status_code == 409


async def test_idempotency_key_required(client: AsyncClient, make_user, make_event_on_sale):
    sale = await make_event_on_sale()
    user = await make_user()
    r = await client.post(
        "/api/v1/orders",
        json={"event_id": sale.event.id, "items": [{"ticket_type_id": 1, "quantity": 1}]},
        headers=user.headers,
    )
    assert r.status_code == 422


async def test_cannot_read_other_users_order(client: AsyncClient, make_user, make_event_on_sale):
    sale = await make_event_on_sale()
    owner, other = await make_user(), await make_user()
    order_id = (
        await place_order(client, owner.headers, sale.event.id, [(sale.ticket_types[0].id, 1)])
    ).json()["id"]

    assert (
        await client.get(f"/api/v1/orders/{order_id}", headers=owner.headers)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/orders/{order_id}", headers=other.headers)
    ).status_code == 404


# ------------------------------------------------------------------ 併發


async def test_concurrent_buyers_never_oversell(client: AsyncClient, make_user, make_event_on_sale):
    """50 個人同時搶 10 張票：恰好 10 人成功、40 人 409，庫存剛好歸零。"""
    sale = await make_event_on_sale((10, "100", 4))
    tt = sale.ticket_types[0]
    buyers = [await make_user(UserRole.USER) for _ in range(50)]

    responses = await asyncio.gather(
        *(place_order(client, b.headers, sale.event.id, [(tt.id, 1)]) for b in buyers)
    )

    codes = sorted(r.status_code for r in responses)
    assert codes.count(201) == 10
    assert codes.count(409) == 40
    assert await available(tt.id) == 0


async def test_concurrent_retries_with_same_key_create_one_order(
    client: AsyncClient, make_user, make_event_on_sale
):
    """同一個人連點 10 次（同一個 key 同時送出）：只會有 1 張訂單、只扣 1 次。"""
    sale = await make_event_on_sale((10, "100", 4))
    tt = sale.ticket_types[0]
    user = await make_user()
    key = new_key()

    responses = await asyncio.gather(
        *(
            place_order(client, user.headers, sale.event.id, [(tt.id, 2)], key=key)
            for _ in range(10)
        )
    )

    assert {r.status_code for r in responses} <= {200, 201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert await available(tt.id) == 8
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(Order)) == 1


async def test_concurrent_orders_respect_max_per_user(
    client: AsyncClient, make_user, make_event_on_sale
):
    """同一人用不同 key 同時下 5 筆、每筆 2 張，上限 4 → 最多成功 2 筆。"""
    sale = await make_event_on_sale((100, "100", 4))
    tt = sale.ticket_types[0]
    user = await make_user()

    responses = await asyncio.gather(
        *(place_order(client, user.headers, sale.event.id, [(tt.id, 2)]) for _ in range(5))
    )

    assert [r.status_code for r in responses].count(201) == 2
    assert await available(tt.id) == 96
