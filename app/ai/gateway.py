"""AI Gateway：所有 LLM 呼叫的唯一入口。

一次呼叫的流程：
  1. 輸入護欄：Prompt Injection → 直接擋下；個資 → 遮罩後才送出
  2. 用量保護：同一人同時只能有一個 AI 請求、每人每分鐘／每日次數、全站每日花費上限
     （全部在呼叫模型「之前」檢查；被擋下的請求不會花到任何錢）
  3. 路由：簡單任務先走地端（免費），複雜任務走雲端
  4. 降級：地端失敗／逾時 → 自動改走雲端；全部失敗 → 友善錯誤，不讓主服務崩潰
  5. LLMOps：每次呼叫（含失敗與被擋）都記一筆指標
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from functools import lru_cache

from sqlalchemy import func, select

from app.ai.guardrails import MaskResult, detect_prompt_injection, mask_pii
from app.ai.providers import (
    AnthropicProvider,
    ChatResult,
    Effort,
    LLMError,
    LLMProvider,
    LLMRefusal,
    LLMResult,
    OpenAICompatibleProvider,
)
from app.core.config import Settings, get_settings
from app.core.errors import ServiceUnavailableError, TooManyRequestsError, UnprocessableError
from app.core.request_id import get_request_id
from app.db.models import LLMCall
from app.db.session import SessionLocal

# 每百萬 token 的美元價格（輸入, 輸出）。
# 地端模型不計 token 費用（成本在 GPU 租金，見 scripts/estimate_vram.py）
PRICES_PER_MTOK: dict[str, tuple[Decimal, Decimal]] = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
    "claude-sonnet-5-5": (Decimal("2.00"), Decimal("10.00")),
    "claude-opus-5-5": (Decimal("4.00"), Decimal("20.00")),
}


def estimate_cost(result: LLMResult, kind: str) -> Decimal:
    if kind == "local":
        return Decimal("0")
    price_in, price_out = PRICES_PER_MTOK.get(result.model, (Decimal("0"), Decimal("0")))
    cost = (result.prompt_tokens * price_in + result.completion_tokens * price_out) / 1_000_000
    return cost.quantize(Decimal("0.000001"))


class TaskKind(StrEnum):
    SIMPLE = "simple"  # 分類、抽取：小模型就夠，優先地端
    COMPLEX = "complex"  # 多步推理、需要高品質：直接雲端


@dataclass
class GatewayResponse:
    text: str
    model: str
    route: str
    fallback_used: bool
    pii_masked: dict[str, int] = field(default_factory=dict)


class LLMGateway:
    def __init__(
        self,
        *,
        cloud: LLMProvider | None,
        local: LLMProvider | None,
        daily_budget_usd: float,
        user_requests_per_minute: int,
        user_requests_per_day: int = 20,
    ) -> None:
        self.cloud = cloud
        self.local = local
        self.daily_budget = Decimal(str(daily_budget_usd))
        self.per_minute = user_requests_per_minute
        self.per_day = user_requests_per_day
        self._in_flight: set[int] = set()

    @asynccontextmanager
    async def user_slot(self, user_id: int | None) -> AsyncIterator[None]:
        """同一個使用者同時只能有一個 AI 請求在跑。

        次數限制是「數 llm_calls 裡已經寫入的紀錄」，如果同一人一口氣送 10 個並行請求，
        每個請求檢查時前面的都還沒寫入 → 全部通過。先佔位就能堵住這個洞。
        （單一 instance 的記憶體鎖；多台機器時要換成 Redis / DB advisory lock）
        """
        if user_id is None:  # 只有離線腳本（scripts/eval_ai.py）會不帶使用者
            yield
            return
        if user_id in self._in_flight:
            raise TooManyRequestsError("上一個 AI 請求還在處理中，請稍候")
        self._in_flight.add(user_id)
        try:
            yield
        finally:
            self._in_flight.discard(user_id)

    def _route(self, task: TaskKind) -> list[LLMProvider]:
        if task == TaskKind.SIMPLE:
            candidates = [self.local, self.cloud]  # 地端優先，失敗再降級到雲端
        else:
            candidates = [self.cloud]
        return [p for p in candidates if p is not None]

    async def generate(
        self,
        *,
        user_id: int | None,
        task_name: str,
        task: TaskKind,
        system: str,
        user_text: str,
        history: list[dict] | None = None,
        max_tokens: int = 1024,
        effort: Effort = "low",
        json_schema: dict | None = None,
        documents: str | None = None,
    ) -> GatewayResponse:
        """documents：RAG 檢索到的內容（系統提供、非使用者輸入），會放在使用者問題之前。"""
        providers = self._route(task)
        if not providers:
            raise ServiceUnavailableError("AI 服務目前未啟用")
        async with self.user_slot(user_id):
            return await self._generate(
                providers=providers,
                user_id=user_id,
                task_name=task_name,
                task=task,
                system=system,
                user_text=user_text,
                history=history,
                max_tokens=max_tokens,
                effort=effort,
                json_schema=json_schema,
                documents=documents,
            )

    async def _generate(
        self,
        *,
        providers: list[LLMProvider],
        user_id: int | None,
        task_name: str,
        task: TaskKind,
        system: str,
        user_text: str,
        history: list[dict] | None,
        max_tokens: int,
        effort: Effort,
        json_schema: dict | None,
        documents: str | None,
    ) -> GatewayResponse:
        # (1) 輸入護欄 (2) 用量保護 —— 一定在第一次呼叫 provider 之前
        masked = await self.guard_input(user_id=user_id, task_name=task_name, user_text=user_text)

        content = masked.text if documents is None else f"{documents}\n\n{masked.text}"
        messages = [*(history or []), {"role": "user", "content": content}]
        guardrail = "pii_masked" if masked.triggered else None

        # (3)(4) 路由與降級
        for attempt, provider in enumerate(providers):
            try:
                result = await provider.complete(
                    system=system,
                    messages=messages,
                    max_tokens=max_tokens,
                    effort=effort,
                    json_schema=json_schema,
                )
            except LLMRefusal:
                await self._record(
                    user_id=user_id,
                    task=task_name,
                    route=provider.kind,
                    status="refused",
                    model=provider.model,
                    guardrail=guardrail,
                    fallback=attempt > 0,
                )
                raise UnprocessableError("抱歉，這個問題我沒辦法回答") from None
            except LLMError as exc:
                await self._record(
                    user_id=user_id,
                    task=task_name,
                    route=provider.kind,
                    status="error",
                    model=provider.model,
                    guardrail=guardrail,
                    fallback=attempt > 0,
                    error=str(exc)[:200],
                )
                continue  # 換下一個 provider

            # (5) LLMOps 指標
            await self._record(
                user_id=user_id,
                task=task_name,
                route=provider.kind,
                status="ok",
                model=result.model,
                guardrail=guardrail,
                fallback=attempt > 0,
                result=result,
            )
            return GatewayResponse(
                text=result.text,
                model=result.model,
                route=provider.kind,
                fallback_used=attempt > 0,
                pii_masked=masked.found,
            )

        raise ServiceUnavailableError("AI 服務暫時無法使用，請稍後再試")

    async def guard_input(
        self, *, user_id: int | None, task_name: str, user_text: str
    ) -> MaskResult:
        """護欄 + 用量保護；通過才回傳遮罩後的文字。所有 LLM 功能（含 Agent）都先經過這裡。"""
        injection = detect_prompt_injection(user_text)
        if injection.blocked:
            await self._record(
                user_id=user_id,
                task=task_name,
                route="none",
                status="blocked",
                guardrail="prompt_injection",
            )
            raise UnprocessableError(
                "這則訊息被安全機制攔截，請換個方式描述你的問題",
                details={"guardrail": "prompt_injection", "rules": injection.rules},
            )
        masked = mask_pii(user_text)
        await self._check_limits(user_id)  # 在花錢之前檢查
        return masked

    async def chat_step(
        self,
        *,
        user_id: int | None,
        task_name: str,
        system: str,
        messages: list,
        tools: list[dict],
        guardrail: str | None,
        max_tokens: int = 2048,
        effort: Effort = "low",
    ) -> ChatResult:
        """Agent 的一輪：只走雲端（工具呼叫屬於複雜任務），每輪都記 LLMOps 指標。"""
        provider = self.cloud
        if provider is None or not hasattr(provider, "chat"):
            raise ServiceUnavailableError("AI 服務目前未啟用")
        # Agent 一個請求會呼叫模型好幾輪：每一輪都重新檢查全站預算，額度用完就立刻停
        await self._check_budget()
        try:
            result: ChatResult = await provider.chat(
                system=system, messages=messages, tools=tools, max_tokens=max_tokens, effort=effort
            )
        except LLMRefusal:
            await self._record(
                user_id=user_id,
                task=task_name,
                route="cloud",
                status="refused",
                model=provider.model,
                guardrail=guardrail,
            )
            raise UnprocessableError("抱歉，這個問題我沒辦法回答") from None
        except LLMError as exc:
            await self._record(
                user_id=user_id,
                task=task_name,
                route="cloud",
                status="error",
                model=provider.model,
                guardrail=guardrail,
                error=str(exc)[:200],
            )
            raise ServiceUnavailableError("AI 服務暫時無法使用，請稍後再試") from exc
        await self._record(
            user_id=user_id,
            task=task_name,
            route="cloud",
            status="ok",
            model=result.model,
            guardrail=guardrail,
            result=LLMResult(
                text=result.text,
                model=result.model,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                ttft_ms=None,
                total_latency_ms=result.total_latency_ms,
            ),
        )
        return result

    async def _check_limits(self, user_id: int | None) -> None:
        now = datetime.now(UTC)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if user_id is not None:
            async with SessionLocal() as db:
                per_user = (
                    select(func.count()).select_from(LLMCall).where(LLMCall.user_id == user_id)
                )
                recent = await db.scalar(
                    per_user.where(LLMCall.created_at > now - timedelta(minutes=1))
                )
                if recent >= self.per_minute:
                    raise TooManyRequestsError("AI 使用次數太頻繁，請稍後再試")
                today = await db.scalar(per_user.where(LLMCall.created_at >= day_start))
                if today >= self.per_day:
                    raise TooManyRequestsError("你今天的 AI 使用次數已達上限，明天再來吧")
        await self._check_budget()

    async def _check_budget(self) -> None:
        day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        async with SessionLocal() as db:
            spent = await db.scalar(
                select(func.coalesce(func.sum(LLMCall.estimated_cost_usd), 0)).where(
                    LLMCall.created_at >= day_start
                )
            )
            if Decimal(spent) >= self.daily_budget:
                raise ServiceUnavailableError("今日 AI 額度已用完，明天再來吧")

    async def _record(
        self,
        *,
        user_id: int | None,
        task: str,
        route: str,
        status: str,
        model: str | None = None,
        guardrail: str | None = None,
        fallback: bool = False,
        error: str | None = None,
        result: LLMResult | None = None,
    ) -> None:
        """用獨立的 session 寫入：就算呼叫端的交易之後 rollback，花掉的錢與指標仍要留下。"""
        row = LLMCall(
            user_id=user_id,
            request_id=get_request_id(),
            task=task,
            route=route,
            model_name=model,
            status=status,
            guardrail_triggered=guardrail,
            fallback_used=fallback,
            error=error,
        )
        if result is not None:
            row.prompt_tokens = result.prompt_tokens
            row.completion_tokens = result.completion_tokens
            row.ttft_ms = result.ttft_ms
            row.total_latency_ms = result.total_latency_ms
            row.estimated_cost_usd = estimate_cost(result, route)
        async with SessionLocal() as db:
            db.add(row)
            await db.commit()


def build_gateway(settings: Settings) -> LLMGateway:
    cloud = None
    # 空字串也視為「沒設定」（docker-compose 沒帶值時會傳空字串進來）
    if settings.anthropic_api_key and settings.anthropic_api_key.get_secret_value():
        cloud = AnthropicProvider(
            api_key=settings.anthropic_api_key.get_secret_value(),
            model=settings.llm_cloud_model,
            timeout_seconds=settings.llm_cloud_timeout_seconds,
        )
    local = None
    if settings.llm_local_base_url:
        local = OpenAICompatibleProvider(
            base_url=settings.llm_local_base_url,
            model=settings.llm_local_model,
            timeout_seconds=settings.llm_local_timeout_seconds,
        )
    return LLMGateway(
        cloud=cloud,
        local=local,
        daily_budget_usd=settings.llm_daily_budget_usd,
        user_requests_per_minute=settings.llm_user_requests_per_minute,
        user_requests_per_day=settings.llm_user_requests_per_day,
    )


@lru_cache
def get_gateway() -> LLMGateway:
    """FastAPI 依賴；測試時用 app.dependency_overrides 換成假的 provider。"""
    return build_gateway(get_settings())
