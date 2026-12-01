from typing import Annotated

from fastapi import APIRouter, Header, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, CurrentUser
from app.core.errors import NotFoundError
from app.db.models import Order, Ticket
from app.schemas import OrderCreate, OrderOut, TicketOut
from app.services.orders import create_order, get_order_with_items

router = APIRouter(prefix="/orders", tags=["orders"])

IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=64,
        description="由前端在使用者按下購買時產生（建議 UUID）；重試時帶同一個值",
    ),
]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "冪等重放：回傳先前用同一個 key 建立的訂單"}},
)
async def place_order(
    data: OrderCreate,
    idempotency_key: IdempotencyKey,
    db: DB,
    user: CurrentUser,
    response: Response,
) -> OrderOut:
    order, created = await create_order(db, user=user, data=data, idempotency_key=idempotency_key)
    if not created:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotent-Replayed"] = "true"
    return OrderOut.model_validate(order)


@router.get("")
async def list_my_orders(db: DB, user: CurrentUser) -> list[OrderOut]:
    rows = await db.scalars(
        select(Order)
        .where(Order.user_id == user.id)  # 只查自己的訂單
        .options(selectinload(Order.items))
        .order_by(Order.id.desc())
    )
    return [OrderOut.model_validate(o) for o in rows]


@router.get("/{order_id}")
async def get_my_order(order_id: int, db: DB, user: CurrentUser) -> OrderOut:
    order = await get_order_with_items(db, order_id)
    # 別人的訂單一律回 404（而非 403），不洩漏「這個訂單存在」
    if order is None or order.user_id != user.id:
        raise NotFoundError("order not found")
    return OrderOut.model_validate(order)


@router.get("/{order_id}/tickets")
async def list_order_tickets(order_id: int, db: DB, user: CurrentUser) -> list[TicketOut]:
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise NotFoundError("order not found")
    rows = await db.scalars(select(Ticket).where(Ticket.order_id == order_id).order_by(Ticket.id))
    return [TicketOut.model_validate(t) for t in rows]
