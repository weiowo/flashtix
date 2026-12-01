"""金流 Webhook：驗簽 → 去重 → 依訂單狀態決定結果。"""

import hashlib
import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import NotFoundError, UnauthorizedError
from app.db.models import (
    Order,
    OrderStatus,
    PaymentEvent,
    PaymentEventStatus,
    Ticket,
)
from app.schemas import PaymentWebhookIn
from app.services.audit import add_audit_log


def sign_payload(body: bytes) -> str:
    """HMAC-SHA256(secret, body) 的 hex。金流商用同一把 secret 簽，我們重算比對。"""
    secret = get_settings().payment_webhook_secret.get_secret_value().encode()
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, signature: str | None) -> None:
    # compare_digest：比較時間固定，避免「時序攻擊」逐字猜出正確簽章
    if not signature or not hmac.compare_digest(sign_payload(body), signature):
        raise UnauthorizedError("invalid webhook signature")


def generate_ticket_code() -> str:
    # 不可預測的隨機碼（不是流水號），避免別人猜出他人的票券代碼
    return secrets.token_hex(8).upper()  # 16 個十六進位字元


async def handle_payment_webhook(
    db: AsyncSession, *, payload: PaymentWebhookIn, raw_body: bytes
) -> PaymentEventStatus | None:
    """回傳這次事件的處理結果；None 代表是重複事件（已處理過）。"""

    # (1) 鎖住訂單列：與「逾時釋放排程」互斥（排程用 SKIP LOCKED 會跳過正在付款的訂單）
    order = await db.scalar(
        select(Order)
        .where(Order.id == payload.order_id)
        .options(selectinload(Order.items))
        .with_for_update()
    )
    if order is None:
        raise NotFoundError("order not found")

    # (2) 依狀態決定結果（純規則，不交給 LLM 判斷）
    if payload.status != "succeeded":
        outcome = PaymentEventStatus.IGNORED
    elif order.status == OrderStatus.PENDING:
        outcome = PaymentEventStatus.PROCESSED
    elif order.status == OrderStatus.EXPIRED:
        outcome = PaymentEventStatus.NEEDS_REFUND  # 錢收了但票已釋放 → 人工退款
    else:
        outcome = PaymentEventStatus.IGNORED  # 已 PAID / CANCELLED / REFUNDED

    # (3) 資料庫層級去重：external_event_id 有 UNIQUE，重複事件 INSERT 不會成功
    inserted_id = await db.scalar(
        insert(PaymentEvent)
        .values(
            external_event_id=payload.event_id,
            order_id=order.id,
            payload_hash=hashlib.sha256(raw_body).hexdigest(),
            status=outcome,
        )
        .on_conflict_do_nothing(index_elements=["external_event_id"])
        .returning(PaymentEvent.id)
    )
    if inserted_id is None:
        await db.rollback()
        return None

    # (4) 執行結果
    if outcome == PaymentEventStatus.PROCESSED:
        order.status = OrderStatus.PAID
        db.add_all(
            Ticket(
                ticket_code=generate_ticket_code(),
                order_id=order.id,
                ticket_type_id=item.ticket_type_id,
                user_id=order.user_id,
            )
            for item in order.items
            for _ in range(item.quantity)
        )
        add_audit_log(
            db,
            actor_id=None,
            action="order.paid",
            target_type="order",
            target_id=order.id,
            diff={"status": ["PENDING", "PAID"], "payment_event": payload.event_id},
        )
    elif outcome == PaymentEventStatus.NEEDS_REFUND:
        add_audit_log(
            db,
            actor_id=None,
            action="payment.needs_refund",
            target_type="order",
            target_id=order.id,
            diff={"order_status": order.status.value, "payment_event": payload.event_id},
        )

    await db.commit()
    return outcome
