import asyncio

from httpx import AsyncClient

from app.db.models import UserRole
from tests.helpers import place_order, send_webhook


async def _paid_ticket(client, make_user, make_event_on_sale, organizer=None) -> str:
    sale = await make_event_on_sale((10, "500", 4), organizer=organizer)
    user = await make_user()
    order = (
        await place_order(client, user.headers, sale.event.id, [(sale.ticket_types[0].id, 1)])
    ).json()
    await send_webhook(
        client, {"event_id": f"evt_{order['id']}", "order_id": order["id"], "status": "succeeded"}
    )
    tickets = (
        await client.get(f"/api/v1/orders/{order['id']}/tickets", headers=user.headers)
    ).json()
    return tickets[0]["ticket_code"]


async def test_verify_then_reject_second_scan(client: AsyncClient, make_user, make_event_on_sale):
    code = await _paid_ticket(client, make_user, make_event_on_sale)
    staff = await make_user(UserRole.STAFF)

    first = await client.post(f"/api/v1/tickets/{code}/verify", headers=staff.headers)
    second = await client.post(f"/api/v1/tickets/{code}/verify", headers=staff.headers)

    assert first.status_code == 200
    assert first.json()["status"] == "USED"
    assert second.status_code == 409
    assert second.json()["error"]["details"]["status"] == "USED"


async def test_concurrent_scans_only_one_succeeds(
    client: AsyncClient, make_user, make_event_on_sale
):
    """同一張票被 10 個閘口同時掃：只有 1 個成功。"""
    code = await _paid_ticket(client, make_user, make_event_on_sale)
    staff = await make_user(UserRole.STAFF)

    responses = await asyncio.gather(
        *(client.post(f"/api/v1/tickets/{code}/verify", headers=staff.headers) for _ in range(10))
    )

    codes = [r.status_code for r in responses]
    assert codes.count(200) == 1
    assert codes.count(409) == 9


async def test_regular_user_cannot_verify(client: AsyncClient, make_user, make_event_on_sale):
    code = await _paid_ticket(client, make_user, make_event_on_sale)
    user = await make_user(UserRole.USER)
    r = await client.post(f"/api/v1/tickets/{code}/verify", headers=user.headers)
    assert r.status_code == 403


async def test_organizer_can_only_verify_own_event(
    client: AsyncClient, make_user, make_event_on_sale
):
    owner = await make_user(UserRole.ORGANIZER)
    code = await _paid_ticket(client, make_user, make_event_on_sale, organizer=owner)
    stranger = await make_user(UserRole.ORGANIZER)

    assert (
        await client.post(f"/api/v1/tickets/{code}/verify", headers=stranger.headers)
    ).status_code == 403
    assert (
        await client.post(f"/api/v1/tickets/{code}/verify", headers=owner.headers)
    ).status_code == 200


async def test_unknown_ticket_404(client: AsyncClient, make_user) -> None:
    staff = await make_user(UserRole.STAFF)
    r = await client.post("/api/v1/tickets/NOPE/verify", headers=staff.headers)
    assert r.status_code == 404
