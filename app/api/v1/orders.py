from typing import Annotated

from fastapi import APIRouter, Header, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.db.models import Order, OrderStatus, Ticket
from app.schemas import DemoPaymentOut, OrderCreate, OrderOut, PaymentWebhookIn, TicketOut
from app.services.orders import create_order, get_order_with_items
from app.services.payments import handle_payment_webhook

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


@router.post(
    "/{order_id}/demo-pay",
    summary="Demo 模擬付款（DEMO_PAYMENTS_ENABLED=true 才開放）",
    description=(
        "讓訂單本人把 PENDING 訂單標成已付款。內部組出一個「假的金流成功事件」，"
        "交給和 POST /webhooks/payment 完全相同的處理函式：同樣鎖訂單、同樣用 event_id 去重、"
        "同樣發票。event_id 由訂單 ID 決定，所以重複按也只會付款一次。"
    ),
)
async def demo_pay(order_id: int, db: DB, user: CurrentUser) -> DemoPaymentOut:
    if not get_settings().demo_payments_enabled:
        raise NotFoundError("not found")  # 關閉時假裝這個端點不存在
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise NotFoundError("order not found")
    if order.status not in (OrderStatus.PENDING, OrderStatus.PAID):
        raise ConflictError(f"order is {order.status.value}, cannot pay")

    payload = PaymentWebhookIn(
        event_id=f"demo-order-{order.id}",  # 同一張訂單永遠同一個 event_id → 天然冪等
        order_id=order.id,
        status="succeeded",
        amount=order.total_amount,
    )
    outcome = await handle_payment_webhook(
        db, payload=payload, raw_body=payload.model_dump_json().encode()
    )
    db.expire_all()  # handler 可能已 commit / rollback：重新讀取最新狀態
    refreshed = await get_order_with_items(db, order_id)
    assert refreshed is not None
    return DemoPaymentOut(
        result="duplicate" if outcome is None else outcome.value,
        order=OrderOut.model_validate(refreshed),
    )
