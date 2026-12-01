from httpx import AsyncClient

from app.db.models import UserRole

EVENT = {
    "title": "Spring Live",
    "starts_at": "2030-04-01T19:00:00+08:00",
    "ends_at": "2030-04-01T22:00:00+08:00",
}
TICKET_TYPE = {
    "name": "GA",
    "price": "1200",
    "total_quantity": 50,
    "sale_starts_at": "2030-03-01T12:00:00+08:00",
    "sale_ends_at": "2030-03-31T23:59:00+08:00",
}


async def test_organizer_flow(client: AsyncClient, make_user) -> None:
    org = await make_user(UserRole.ORGANIZER)

    r = await client.post("/api/v1/events", json=EVENT, headers=org.headers)
    assert r.status_code == 201
    event_id = r.json()["id"]
    assert r.json()["status"] == "DRAFT"

    # 草稿不公開
    assert (await client.get(f"/api/v1/events/{event_id}")).status_code == 404

    # 沒有票種不能發佈
    r = await client.post(f"/api/v1/events/{event_id}/publish", headers=org.headers)
    assert r.status_code == 409

    r = await client.post(
        f"/api/v1/events/{event_id}/ticket-types", json=TICKET_TYPE, headers=org.headers
    )
    assert r.status_code == 201
    assert r.json()["available_quantity"] == 50

    r = await client.post(f"/api/v1/events/{event_id}/publish", headers=org.headers)
    assert r.status_code == 200
    assert r.json()["status"] == "PUBLISHED"

    listed = (await client.get("/api/v1/events")).json()
    assert [e["id"] for e in listed] == [event_id]


async def test_user_cannot_create_event(client: AsyncClient, make_user) -> None:
    user = await make_user(UserRole.USER)
    r = await client.post("/api/v1/events", json=EVENT, headers=user.headers)
    assert r.status_code == 403


async def test_organizer_cannot_touch_others_event(client: AsyncClient, make_user) -> None:
    owner = await make_user(UserRole.ORGANIZER)
    other = await make_user(UserRole.ORGANIZER)
    event_id = (await client.post("/api/v1/events", json=EVENT, headers=owner.headers)).json()["id"]

    r = await client.patch(
        f"/api/v1/events/{event_id}", json={"title": "hijacked"}, headers=other.headers
    )
    assert r.status_code == 403

    admin = await make_user(UserRole.ADMIN)
    r = await client.patch(
        f"/api/v1/events/{event_id}", json={"title": "fixed"}, headers=admin.headers
    )
    assert r.status_code == 200


async def test_naive_datetime_rejected(client: AsyncClient, make_user) -> None:
    org = await make_user(UserRole.ORGANIZER)
    body = {**EVENT, "starts_at": "2030-04-01T19:00:00"}  # 沒有時區
    r = await client.post("/api/v1/events", json=body, headers=org.headers)
    assert r.status_code == 422
