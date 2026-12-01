from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import case, func, select

from app.ai.agent import run_agent
from app.ai.embeddings import Embedder, get_embedder
from app.ai.gateway import LLMGateway, TaskKind, get_gateway
from app.ai.guardrails import detect_prompt_injection, mask_pii
from app.api.deps import DB, CurrentUser, require_roles
from app.core.errors import UnprocessableError
from app.db.models import LLMCall, User, UserRole

router = APIRouter(prefix="/ai", tags=["ai"])
TAIPEI = ZoneInfo("Asia/Taipei")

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


# ---------------------------------------------------------------- 活動草稿助手（Structured Output）

# 給模型的 JSON Schema：Structured Outputs 保證回傳「格式」正確；「內容」是否合理再由 Pydantic 驗證
EVENT_DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "starts_at": {"type": "string", "description": "ISO 8601 with timezone offset"},
        "ends_at": {"type": "string", "description": "ISO 8601 with timezone offset"},
        "policy_text": {"type": "string"},
        "ticket_types": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "price": {"type": "integer"},
                    "total_quantity": {"type": "integer"},
                    "max_per_user": {"type": "integer"},
                },
                "required": ["name", "price", "total_quantity", "max_per_user"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "description", "starts_at", "ends_at", "policy_text", "ticket_types"],
    "additionalProperties": False,
}

DRAFT_SYSTEM = """You turn an organizer's free-form description into a structured event draft for a
ticketing platform in Taiwan. Rules:
- Times are Asia/Taipei (+08:00) unless stated otherwise; output ISO 8601 with offset.
- If the end time is not given, assume the event lasts 3 hours.
- Prices are integers in TWD. If max tickets per person is not given, use 4.
- Write title, description and policy_text in Traditional Chinese.
- policy_text: refund and entry rules mentioned by the organizer; if none, write a short default
  (full refund until 7 days before the event; one person per ticket).
- Do not invent ticket types the organizer did not mention; if none are mentioned, create one
  "一般票" with price 0 and total_quantity 100."""


class DraftTicketType(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price: int = Field(ge=0, le=1_000_000)
    total_quantity: int = Field(gt=0, le=1_000_000)
    max_per_user: int = Field(gt=0, le=100)


class EventDraftOut(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    policy_text: str
    ticket_types: list[DraftTicketType] = Field(min_length=1, max_length=20)


class EventDraftResponse(BaseModel):
    draft: EventDraftOut
    model: str
    route: str
    note: str = "這是草稿，尚未建立活動。請確認後再呼叫 POST /api/v1/events 建立。"


@router.post(
    "/event-draft", summary="用自然語言產生活動草稿（Structured Output；不會自動建立活動）"
)
async def event_draft(
    data: MessageIn,
    user: Annotated[User, Depends(require_roles(UserRole.ORGANIZER, UserRole.ADMIN))],
    gateway: Gateway,
) -> EventDraftResponse:
    today = datetime.now(UTC).astimezone(TAIPEI).date().isoformat()
    resp = await gateway.generate(
        user_id=user.id,
        task_name="event_draft",
        task=TaskKind.SIMPLE,  # 結構化抽取：規格書要求優先走地端
        system=DRAFT_SYSTEM,
        user_text=data.message,
        documents=f"Today is {today} (Asia/Taipei).",
        max_tokens=1500,
        effort="low",
        json_schema=EVENT_DRAFT_SCHEMA,
    )
    try:
        # 模型輸出 = 不可信輸入：再用 Pydantic 驗證內容（時區、數字範圍、結束時間在開始之後）
        draft = EventDraftOut.model_validate_json(resp.text)
        if draft.ends_at <= draft.starts_at:
            raise ValueError("ends_at must be after starts_at")
    except ValueError as exc:  # pydantic.ValidationError 也是 ValueError
        raise UnprocessableError("AI 產生的草稿格式不正確，請把描述寫得更具體一點再試一次") from exc
    # 人在迴圈（human-in-the-loop）：只回傳草稿，由主辦方確認後才真的建立活動
    return EventDraftResponse(draft=draft, model=resp.model, route=resp.route)


# ---------------------------------------------------------------- 客服 Agent


class ToolTraceOut(BaseModel):
    name: str
    input: dict
    ok: bool


class AgentOut(BaseModel):
    answer: str
    steps: int
    model: str | None
    tool_calls: list[ToolTraceOut]
    pii_masked: dict[str, int]


@router.post("/agent", summary="客服 Agent：可查自己的訂單、活動餘票與政策（唯讀，權限隔離）")
async def agent(
    data: MessageIn,
    db: DB,
    user: CurrentUser,
    gateway: Gateway,
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> AgentOut:
    result = await run_agent(
        gateway=gateway, db=db, user=user, embedder=embedder, message=data.message
    )
    return AgentOut(
        answer=result.answer,
        steps=result.steps,
        model=result.model,
        tool_calls=[ToolTraceOut(name=t.name, input=t.input, ok=t.ok) for t in result.tool_calls],
        pii_masked=result.pii_masked,
    )
