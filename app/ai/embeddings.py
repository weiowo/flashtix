"""文字 → 向量（embedding）。

用開源的 BGE 中文模型在本機 CPU 上跑（fastembed / ONNX Runtime），不需要 API key、不花錢。
Claude API 本身不提供 embedding，所以這一步在地端完成。
"""

import asyncio
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError

EMBEDDING_DIM = 512  # bge-small-zh-v1.5 的向量維度；換模型時要一起改，並重建 document_chunks


class Embedder(Protocol):
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    dim = EMBEDDING_DIM

    def __init__(self, model_name: str, cache_dir: str | None = None) -> None:
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._model = None  # 延遲載入：第一次用到才載入（約 90 MB），不拖慢啟動

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(self._model_name, cache_dir=self._cache_dir)
        return self._model

    # 模型推論是 CPU 密集的同步程式碼 → 丟到 thread 執行，不卡住 async 事件迴圈
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        def run() -> list[list[float]]:
            return [v.tolist() for v in self._load().embed(texts)]

        return await asyncio.to_thread(run)

    async def embed_query(self, text: str) -> list[float]:
        # BGE 對「查詢」會自動加上專用的指令前綴，檢索效果比直接 embed 好
        def run() -> list[float]:
            return next(iter(self._load().query_embed([text]))).tolist()

        return await asyncio.to_thread(run)


class DisabledEmbedder:
    """EMBEDDINGS_ENABLED=false 時使用：完全不載入模型（省下約 150 MB 記憶體），
    用到 RAG 的端點回 503，其餘 API 不受影響（優雅降級）。"""

    dim = EMBEDDING_DIM

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise ServiceUnavailableError("RAG 功能目前未啟用")

    async def embed_query(self, text: str) -> list[float]:
        raise ServiceUnavailableError("RAG 功能目前未啟用")


@lru_cache
def get_embedder() -> Embedder:
    """FastAPI 依賴；測試時換成不需要下載模型的假 embedder。"""
    settings = get_settings()
    if not settings.embeddings_enabled:
        return DisabledEmbedder()
    return FastEmbedEmbedder(settings.embedding_model, settings.embedding_cache_dir)
