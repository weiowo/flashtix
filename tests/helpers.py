import json
import uuid
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import select

from app.db.models import Order, TicketType
from app.db.session import SessionLocal
from app.services.payments import sign_payload


def new_key() -> str:
    return str(uuid.uuid4())


async def place_order(
    client: AsyncClient,
    headers: dict[str, str],
    event_id: int,
    items: list[tuple[int, int]],
    key: str | None = None,
) -> Response:
    return await client.post(
        "/api/v1/orders",
        json={
            "event_id": event_id,
            "items": [{"ticket_type_id": t, "quantity": q} for t, q in items],
        },
        headers={**headers, "Idempotency-Key": key or new_key()},
    )


async def send_webhook(
    client: AsyncClient, payload: dict[str, Any], *, signature: str | None = None
) -> Response:
    body = json.dumps(payload).encode()
    sig = sign_payload(body) if signature is None else signature
    return await client.post(
        "/api/v1/webhooks/payment",
        content=body,
        headers={"Content-Type": "application/json", "X-Signature": sig},
    )


async def available(ticket_type_id: int) -> int:
    async with SessionLocal() as db:
        return await db.scalar(
            select(TicketType.available_quantity).where(TicketType.id == ticket_type_id)
        )


async def order_status(order_id: int) -> str:
    async with SessionLocal() as db:
        return (await db.get(Order, order_id)).status.value
