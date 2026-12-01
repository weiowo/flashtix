from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from app.ai.gateway import LLMGateway, TaskKind, get_gateway
from app.ai.guardrails import detect_prompt_injection, mask_pii
from app.api.deps import DB, CurrentUser, require_roles
from app.db.models import LLMCall, User, UserRole

router = APIRouter(prefix="/ai", tags=["ai"])

Gateway = Annotated[LLMGateway, Depends(get_gateway)]
Admin = Annotated[User, Depends(require_roles(UserRole.ADMIN))]


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


# ---------------------------------------------------------------- 護欄展示（不花錢）


class GuardrailCheckOut(BaseModel):
    masked_text: str
    pii_found: dict[str, int]
    injection_blocked: bool
    injection_rules: list[str]


@router.post("/guardrails/check", summary="看看一段文字送進 LLM 前會被怎麼處理（不會呼叫 LLM）")
async def check_guardrails(data: MessageIn, _: CurrentUser) -> GuardrailCheckOut:
    masked = mask_pii(data.message)
    injection = detect_prompt_injection(data.message)
    return GuardrailCheckOut(
        masked_text=masked.text,
        pii_found=masked.found,
        injection_blocked=injection.blocked,
        injection_rules=injection.rules,
    )


# ---------------------------------------------------------------- 客服意圖分類（簡單任務）


class Intent(StrEnum):
    REFUND = "refund"
    ORDER_STATUS = "order_status"
    PAYMENT_ISSUE = "payment_issue"
    EVENT_INFO = "event_info"
    TICKET_ENTRY = "ticket_entry"
    OTHER = "other"


CLASSIFY_SYSTEM = (
    "You classify customer-support messages for a ticketing platform.\n"
    "Reply with exactly one label and nothing else. Labels:\n"
    "refund - wants to cancel or get money back\n"
    "order_status - asks about an order or whether purchase succeeded\n"
    "payment_issue - charged but no ticket, payment failed, double charge\n"
    "event_info - asks about event time, venue, rules, policies\n"
    "ticket_entry - QR code, entering the venue, ticket verification\n"
    "other - anything else"
)


class ClassifyOut(BaseModel):
    intent: Intent
    model: str
    route: str
    fallback_used: bool
    pii_masked: dict[str, int]


def parse_intent(raw: str) -> Intent:
    """模型輸出不可全信：只接受白名單裡的值，其他一律 other（確定性的後處理）。"""
    token = raw.strip().strip(".\"'`").lower().split()[0] if raw.strip() else ""
    try:
        return Intent(token)
    except ValueError:
        return Intent.OTHER


@router.post("/classify", summary="把客服訊息分類成意圖（簡單任務：地端優先，失敗降級雲端）")
async def classify(data: MessageIn, user: CurrentUser, gateway: Gateway) -> ClassifyOut:
    resp = await gateway.generate(
        user_id=user.id,
        task_name="classify",
        task=TaskKind.SIMPLE,
        system=CLASSIFY_SYSTEM,
        user_text=data.message,
        max_tokens=16,
        effort="low",
    )
    return ClassifyOut(
        intent=parse_intent(resp.text),
        model=resp.model,
        route=resp.route,
        fallback_used=resp.fallback_used,
        pii_masked=resp.pii_masked,
    )


# ---------------------------------------------------------------- LLMOps 儀表板


class ModelStats(BaseModel):
    model_name: str | None
    route: str
    calls: int
    errors: int
    avg_ttft_ms: float | None
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    prompt_tokens: int
    completion_tokens: int
    cost_usd: Decimal


class MetricsOut(BaseModel):
    today_cost_usd: Decimal
    daily_budget_usd: Decimal
    total_calls: int
    blocked_by_guardrail: int
    pii_masked_calls: int
    fallback_calls: int
    by_model: list[ModelStats]


@router.get("/metrics", summary="LLMOps 指標（僅 ADMIN）")
async def metrics(db: DB, _: Admin, gateway: Gateway) -> MetricsOut:
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    today_cost = await db.scalar(
        select(func.coalesce(func.sum(LLMCall.estimated_cost_usd), 0)).where(
            LLMCall.created_at >= day_start
        )
    )
    totals = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(LLMCall.status == "blocked"),
                func.count().filter(LLMCall.guardrail_triggered == "pii_masked"),
                func.count().filter(LLMCall.fallback_used.is_(True)),
            )
        )
    ).one()
    rows = await db.execute(
        select(
            LLMCall.model_name,
            LLMCall.route,
            func.count(),
            func.count().filter(LLMCall.status != "ok"),
            func.avg(LLMCall.ttft_ms),
            func.avg(LLMCall.total_latency_ms),
            func.percentile_cont(0.95).within_group(LLMCall.total_latency_ms),
            func.coalesce(func.sum(LLMCall.prompt_tokens), 0),
            func.coalesce(func.sum(LLMCall.completion_tokens), 0),
            func.coalesce(func.sum(LLMCall.estimated_cost_usd), 0),
        )
        .where(LLMCall.route != "none")
        .group_by(LLMCall.model_name, LLMCall.route)
        .order_by(case((LLMCall.route == "cloud", 0), else_=1), LLMCall.model_name)
    )

    def _f(v: object) -> float | None:
        return round(float(v), 1) if v is not None else None

    return MetricsOut(
        today_cost_usd=today_cost,
        daily_budget_usd=gateway.daily_budget,
        total_calls=totals[0],
        blocked_by_guardrail=totals[1],
        pii_masked_calls=totals[2],
        fallback_calls=totals[3],
        by_model=[
            ModelStats(
                model_name=r[0],
                route=r[1],
                calls=r[2],
                errors=r[3],
                avg_ttft_ms=_f(r[4]),
                avg_latency_ms=_f(r[5]),
                p95_latency_ms=_f(r[6]),
                prompt_tokens=r[7],
                completion_tokens=r[8],
                cost_usd=r[9],
            )
            for r in rows.all()
        ],
    )
