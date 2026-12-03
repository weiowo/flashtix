"""營運指標與異常偵測（確定性的 SQL 彙總，不經過 LLM）。

MCP Server 與之後的報表都用這裡的函式；輸出只有彙總數字與 id，不含 email 等個資。
"""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Event,
    LLMCall,
    Order,
    OrderStatus,
    PaymentEvent,
    PaymentEventStatus,
    Ticket,
    TicketStatus,
    TicketType,
)
from app.services.simulation import not_sandbox_event

TAIPEI = ZoneInfo("Asia/Taipei")
HIGH_VELOCITY_ORDERS_PER_HOUR = 5  # 一小時內下單超過這個數 → 疑似黃牛／機器人


async def event_metrics(db: AsyncSession) -> list[dict]:
    """每個活動的銷售狀況。"""
    capacity = dict(
        (
            await db.execute(
                select(TicketType.event_id, func.sum(TicketType.total_quantity)).group_by(
                    TicketType.event_id
                )
            )
        ).all()
    )
    paid = {
        row[0]: (row[1], row[2])
        for row in (
            await db.execute(
                select(Order.event_id, func.count(), func.coalesce(func.sum(Order.total_amount), 0))
                .where(Order.status == OrderStatus.PAID)
                .group_by(Order.event_id)
            )
        ).all()
    }
    pending = dict(
        (
            await db.execute(
                select(Order.event_id, func.count())
                .where(Order.status == OrderStatus.PENDING)
                .group_by(Order.event_id)
            )
        ).all()
    )
    tickets = {
        row[0]: (row[1], row[2])
        for row in (
            await db.execute(
                select(
                    TicketType.event_id,
                    func.count(Ticket.id),
                    func.count(Ticket.id).filter(Ticket.status == TicketStatus.USED),
                )
                .join(Ticket, Ticket.ticket_type_id == TicketType.id)
                .group_by(TicketType.event_id)
            )
        ).all()
    }

    events = await db.scalars(select(Event).where(not_sandbox_event()).order_by(Event.starts_at))
    out = []
    for e in events:
        cap = int(capacity.get(e.id) or 0)
        paid_orders, revenue = paid.get(e.id, (0, Decimal("0")))
        issued, used = tickets.get(e.id, (0, 0))
        out.append(
            {
                "event_id": e.id,
                "title": e.title,
                "status": e.status.value,
                "starts_at": e.starts_at.isoformat(),
                "capacity": cap,
                "tickets_issued": issued,
                "sell_through": round(issued / cap, 4) if cap else 0.0,
                "paid_orders": paid_orders,
                "pending_orders": pending.get(e.id, 0),
                "revenue": str(revenue),
                "tickets_verified": used,
            }
        )
    return out


async def order_anomalies(db: AsyncSession, *, hours: int = 24) -> dict:
    """近 N 小時的異常訂單摘要。"""
    since = datetime.now(UTC) - timedelta(hours=hours)
    needs_refund = (
        await db.execute(
            select(PaymentEvent.order_id, PaymentEvent.external_event_id, PaymentEvent.processed_at)
            .where(
                PaymentEvent.status == PaymentEventStatus.NEEDS_REFUND,
                PaymentEvent.processed_at >= since,
            )
            .order_by(PaymentEvent.processed_at.desc())
        )
    ).all()
    expired = await db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.status == OrderStatus.EXPIRED, Order.expires_at >= since)
    )
    ignored_payments = await db.scalar(
        select(func.count())
        .select_from(PaymentEvent)
        .where(
            PaymentEvent.status == PaymentEventStatus.IGNORED, PaymentEvent.processed_at >= since
        )
    )
    last_hour = datetime.now(UTC) - timedelta(hours=1)
    high_velocity = (
        await db.execute(
            select(Order.user_id, func.count().label("orders"))
            .where(Order.created_at >= last_hour)
            .group_by(Order.user_id)
            .having(func.count() >= HIGH_VELOCITY_ORDERS_PER_HOUR)
            .order_by(func.count().desc())
        )
    ).all()
    return {
        "window_hours": hours,
        "payments_needing_refund": [
            {"order_id": oid, "payment_event": ext, "at": at.isoformat()}
            for oid, ext, at in needs_refund
        ],
        "expired_orders": expired,
        "ignored_payment_events": ignored_payments,
        # 只回傳 user_id，不回傳 email：MCP client（外部 AI）不需要知道是誰
        "high_velocity_users": [
            {"user_id": uid, "orders_last_hour": n} for uid, n in high_velocity
        ],
        "high_velocity_threshold": HIGH_VELOCITY_ORDERS_PER_HOUR,
    }


async def daily_report(db: AsyncSession, day: date) -> dict:
    """某一天（台北時間）的營運數字。"""
    start = datetime.combine(day, time.min, tzinfo=TAIPEI)
    end = start + timedelta(days=1)

    async def count(model, *where) -> int:
        return await db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    revenue = await db.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status == OrderStatus.PAID, Order.created_at >= start, Order.created_at < end
        )
    )
    ai = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(LLMCall.estimated_cost_usd), 0),
                func.count().filter(LLMCall.status == "blocked"),
                func.count().filter(LLMCall.fallback_used.is_(True)),
            ).where(LLMCall.created_at >= start, LLMCall.created_at < end)
        )
    ).one()
    return {
        "date": day.isoformat(),
        "orders_created": await count(Order, Order.created_at >= start, Order.created_at < end),
        "orders_paid": await count(
            Order,
            Order.status == OrderStatus.PAID,
            Order.created_at >= start,
            Order.created_at < end,
        ),
        "orders_expired": await count(
            Order,
            Order.status == OrderStatus.EXPIRED,
            Order.expires_at >= start,
            Order.expires_at < end,
        ),
        "revenue": str(revenue),
        "tickets_verified": await count(Ticket, Ticket.used_at >= start, Ticket.used_at < end),
        "payments_needing_refund": await count(
            PaymentEvent,
            PaymentEvent.status == PaymentEventStatus.NEEDS_REFUND,
            PaymentEvent.processed_at >= start,
            PaymentEvent.processed_at < end,
        ),
        "ai_calls": ai[0],
        "ai_cost_usd": str(ai[1]),
        "ai_blocked_by_guardrail": ai[2],
        "ai_fallbacks": ai[3],
    }


def render_daily_report(r: dict, anomalies: dict) -> str:
    """把數字排成 Markdown 草稿；文字潤飾交給呼叫的 AI client。"""
    lines = [
        f"# FlashTix 營運日報（{r['date']}，台北時間）",
        "",
        "## 交易",
        f"- 新訂單：{r['orders_created']}，其中已付款 {r['orders_paid']}",
        f"- 營收：NT$ {r['revenue']}",
        f"- 逾時未付釋放：{r['orders_expired']}",
        f"- 入場核銷：{r['tickets_verified']} 張",
        "",
        "## 需要處理",
        f"- 待人工退款（逾時後才付款）：{r['payments_needing_refund']} 筆",
    ]
    if anomalies["high_velocity_users"]:
        users = ", ".join(
            f"user {u['user_id']}（{u['orders_last_hour']} 筆）"
            for u in anomalies["high_velocity_users"]
        )
        lines.append(f"- 近一小時高頻下單（疑似黃牛）：{users}")
    else:
        lines.append("- 近一小時沒有高頻下單的帳號")
    lines += [
        "",
        "## AI 服務",
        f"- 呼叫次數：{r['ai_calls']}，花費：US$ {r['ai_cost_usd']}",
        f"- 被護欄攔截：{r['ai_blocked_by_guardrail']}，降級到備援模型：{r['ai_fallbacks']}",
    ]
    return "\n".join(lines)
