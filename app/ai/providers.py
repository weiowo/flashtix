"""LLM 供應者：雲端（Claude）與地端（vLLM / Ollama 的 OpenAI 相容 API）。

Gateway 只依賴 LLMProvider 這個介面，所以換供應商、或在測試裡塞假的 provider 都不用改 Gateway。
"""

import json
import time
from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
import httpx

Effort = Literal["low", "medium", "high"]


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    ttft_ms: float | None  # Time To First Token：使用者「多久開始看到字」
    total_latency_ms: float


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class ChatResult:
    """一輪對話的結果；assistant_content 要原封不動放回 messages（含 thinking 區塊）。"""

    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    assistant_content: list
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_latency_ms: float


class LLMError(Exception):
    """供應者失敗（逾時、連線錯誤、服務錯誤）。Gateway 會據此決定是否降級。"""


class LLMRefusal(LLMError):
    """模型基於安全政策拒答。"""


class LLMProvider(Protocol):
    kind: Literal["cloud", "local"]
    model: str

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        max_tokens: int,
        effort: Effort,
        json_schema: dict | None = None,
    ) -> LLMResult: ...


def _ms_since(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


class AnthropicProvider:
    kind: Literal["cloud"] = "cloud"

    def __init__(self, *, api_key: str, model: str, timeout_seconds: float) -> None:
        self.model = model
        # max_retries=1：SDK 會自動重試 429 / 5xx / 連線錯誤一次，避免使用者等太久
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=1
        )

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        max_tokens: int,
        effort: Effort,
        json_schema: dict | None = None,
    ) -> LLMResult:
        start = time.perf_counter()
        ttft: float | None = None
        output_config: dict = {"effort": effort}
        if json_schema is not None:
            # Structured Outputs：保證回傳符合 schema 的 JSON（不用再祈禱模型照格式回）
            output_config["format"] = {"type": "json_schema", "schema": json_schema}
        try:
            # 用串流才量得到 TTFT（第一個字出現的時間）
            async with self._client.messages.stream(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                output_config=output_config,
            ) as stream:
                async for _ in stream.text_stream:
                    if ttft is None:
                        ttft = _ms_since(start)
                final = await stream.get_final_message()
        except anthropic.APIStatusError as exc:  # 4xx / 5xx（SDK 已重試過可重試的錯誤）
            raise LLMError(f"cloud LLM returned HTTP {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:  # 包含逾時
            raise LLMError("cloud LLM unreachable") from exc

        if final.stop_reason == "refusal":
            raise LLMRefusal("cloud LLM declined the request")
        text = "".join(block.text for block in final.content if block.type == "text")
        return LLMResult(
            text=text,
            model=self.model,
            prompt_tokens=final.usage.input_tokens,
            completion_tokens=final.usage.output_tokens,
            ttft_ms=ttft,
            total_latency_ms=_ms_since(start),
        )

    async def chat(
        self,
        *,
        system: str,
        messages: list,
        tools: list[dict],
        max_tokens: int,
        effort: Effort,
    ) -> ChatResult:
        """Agent 用的一輪對話（含工具）。用非串流呼叫：工具輸入很小，也不需要逐字顯示。"""
        start = time.perf_counter()
        try:
            final = await self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
                tools=tools,
                output_config={"effort": effort},
            )
        except anthropic.APIStatusError as exc:
            raise LLMError(f"cloud LLM returned HTTP {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("cloud LLM unreachable") from exc
        if final.stop_reason == "refusal":
            raise LLMRefusal("cloud LLM declined the request")
        return ChatResult(
            text="".join(b.text for b in final.content if b.type == "text"),
            tool_calls=[
                ToolCall(id=b.id, name=b.name, input=dict(b.input))
                for b in final.content
                if b.type == "tool_use"
            ],
            stop_reason=final.stop_reason or "",
            assistant_content=list(final.content),  # 整包放回去，不只取文字
            model=self.model,
            prompt_tokens=final.usage.input_tokens,
            completion_tokens=final.usage.output_tokens,
            total_latency_ms=_ms_since(start),
        )


class OpenAICompatibleProvider:
    """地端推論：vLLM 與 Ollama 都提供 OpenAI 相容的 /v1/chat/completions。"""

    kind: Literal["local"] = "local"

    def __init__(self, *, base_url: str, model: str, timeout_seconds: float) -> None:
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout_seconds

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        max_tokens: int,
        effort: Effort,
        json_schema: dict | None = None,
    ) -> LLMResult:
        start = time.perf_counter()
        ttft: float | None = None
        chunks: list[str] = []
        usage: dict = {}
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if json_schema is not None:  # vLLM / Ollama 支援 OpenAI 格式的 JSON schema 約束
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": json_schema},
            }
        try:
            async with (
                httpx.AsyncClient(timeout=self._timeout) as client,
                client.stream("POST", self._url, json=payload) as resp,
            ):
                resp.raise_for_status()
                async for line in resp.aiter_lines():  # Server-Sent Events：每行 "data: {...}"
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    event = json.loads(line[6:])
                    for choice in event.get("choices", []):
                        delta = choice.get("delta", {}).get("content")
                        if delta:
                            if ttft is None:
                                ttft = _ms_since(start)
                            chunks.append(delta)
                    usage = event.get("usage") or usage
        except (httpx.HTTPError, json.JSONDecodeError) as exc:
            raise LLMError(f"local LLM failed: {type(exc).__name__}") from exc

        return LLMResult(
            text="".join(chunks),
            model=self.model,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            ttft_ms=ttft,
            total_latency_ms=_ms_since(start),
        )
