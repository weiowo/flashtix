"""測試用的假 LLM 與假 embedder：不下載模型、不呼叫 API、結果可預測。"""

import asyncio
import hashlib
import math
import re
from dataclasses import dataclass, field

from app.ai.embeddings import EMBEDDING_DIM
from app.ai.providers import ChatResult, LLMError, LLMResult, ToolCall


@dataclass
class FakeProvider:
    kind: str
    model: str
    reply: str = "refund"
    fail: bool = False
    delay: float = 0.0
    seen: list[list[dict]] = field(default_factory=list)  # provider 實際收到的 messages
    systems: list[str] = field(default_factory=list)
    schemas: list[dict | None] = field(default_factory=list)

    async def complete(
        self, *, system, messages, max_tokens, effort, json_schema=None
    ) -> LLMResult:
        self.seen.append(messages)
        self.systems.append(system)
        self.schemas.append(json_schema)
        await asyncio.sleep(self.delay)
        if self.fail:
            raise LLMError("simulated outage")
        return LLMResult(
            text=self.reply,
            model=self.model,
            prompt_tokens=1000,
            completion_tokens=200,
            ttft_ms=12.0,
            total_latency_ms=40.0,
        )


class FakeEmbedder:
    """把文字的「字元 bigram」雜湊進 512 維向量：字面越像，向量越像。

    不懂語意（「退錢」和「退款」不會比較像），但足以驗證檢索流程、排序與過濾邏輯。
    真實模型的檢索品質由 scripts/eval_ai.py 評估。
    """

    dim = EMBEDDING_DIM

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def _vec(self, text: str) -> list[float]:
        s = re.sub(r"\s+", "", text.lower())
        v = [0.0] * self.dim
        for i in range(len(s) - 1):
            h = int(hashlib.md5(s[i : i + 2].encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("embedding model unavailable")
        return [self._vec(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vec(text)


@dataclass
class FakeAgentProvider:
    """依劇本回應的假模型：每一輪回傳預先寫好的「呼叫工具」或「最終回答」。

    script 的每一項：
      - str：最終回答（stop_reason=end_turn）
      - list[tuple[name, input]]：要呼叫的工具（stop_reason=tool_use）
    """

    script: list
    kind: str = "cloud"
    model: str = "claude-haiku-5-5"
    calls: list[list] = field(default_factory=list)  # 每一輪收到的 messages（快照）

    async def chat(self, *, system, messages, tools, max_tokens, effort) -> ChatResult:
        import copy

        self.calls.append(copy.deepcopy(messages))
        step = self.script[min(len(self.calls), len(self.script)) - 1]
        if isinstance(step, str):
            content = [{"type": "text", "text": step}]
            return ChatResult(step, [], "end_turn", content, self.model, 500, 50, 30.0)
        tool_calls = [
            ToolCall(id=f"toolu_{len(self.calls)}_{i}", name=name, input=inp)
            for i, (name, inp) in enumerate(step)
        ]
        content = [
            {"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in tool_calls
        ]
        return ChatResult("", tool_calls, "tool_use", content, self.model, 500, 50, 30.0)

    async def complete(self, **_kwargs) -> LLMResult:
        raise AssertionError("agent should use chat(), not complete()")
