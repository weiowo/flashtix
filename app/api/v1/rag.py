from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.ai.embeddings import Embedder, get_embedder
from app.ai.gateway import LLMGateway, TaskKind, get_gateway
from app.ai.rag import RAG_SYSTEM, format_documents, index_event_policy, retrieve
from app.api.deps import DB, CurrentUser, OrganizerOrAdmin
from app.core.errors import ForbiddenError, NotFoundError
from app.db.models import Event, EventStatus, UserRole

router = APIRouter(prefix="/events", tags=["rag"])

EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
Gateway = Annotated[LLMGateway, Depends(get_gateway)]


class SourceOut(BaseModel):
    index: int
    chunk_id: int
    content: str
    score: float
    vector_score: float
    keyword_score: float


class SearchOut(BaseModel):
    query: str
    results: list[SourceOut]


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class AskOut(BaseModel):
    answer: str
    sources: list[SourceOut]
    model: str | None
    used_llm: bool


async def _public_event(db: DB, event_id: int) -> Event:
    event = await db.get(Event, event_id)
    if event is None or event.status == EventStatus.DRAFT:
        raise NotFoundError("event not found")
    return event


def _sources(chunks) -> list[SourceOut]:
    return [
        SourceOut(
            index=i,
            chunk_id=c.chunk_id,
            content=c.content,
            score=c.score,
            vector_score=c.vector_score,
            keyword_score=c.keyword_score,
        )
        for i, c in enumerate(chunks, 1)
    ]


@router.get("/{event_id}/policy/search", summary="檢索活動政策（只做檢索、不呼叫 LLM，免費）")
async def search_policy(
    event_id: int,
    db: DB,
    embedder: EmbedderDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    top_k: Annotated[int, Query(ge=1, le=10)] = 3,
) -> SearchOut:
    await _public_event(db, event_id)
    chunks = await retrieve(db, event_id=event_id, query=q, embedder=embedder, top_k=top_k)
    return SearchOut(query=q, results=_sources(chunks))


@router.post("/{event_id}/ask", summary="RAG 問答：根據活動政策回答，附來源")
async def ask_policy(
    event_id: int,
    data: AskIn,
    db: DB,
    user: CurrentUser,
    embedder: EmbedderDep,
    gateway: Gateway,
) -> AskOut:
    await _public_event(db, event_id)
    chunks = await retrieve(db, event_id=event_id, query=data.question, embedder=embedder)
    if not chunks:
        # 沒有任何文件 → 不呼叫 LLM（省錢，也避免模型在沒有依據時亂答）
        return AskOut(
            answer="這個活動沒有提供相關政策說明，建議直接聯繫主辦方。",
            sources=[],
            model=None,
            used_llm=False,
        )
    resp = await gateway.generate(
        user_id=user.id,
        task_name="rag_answer",
        task=TaskKind.COMPLEX,
        system=RAG_SYSTEM,
        user_text=data.question,
        documents=format_documents(chunks),
        max_tokens=400,
        effort="low",
    )
    return AskOut(answer=resp.text, sources=_sources(chunks), model=resp.model, used_llm=True)


class ReindexOut(BaseModel):
    event_id: int
    chunks: int


@router.post("/{event_id}/policy/reindex", summary="重建活動政策的向量索引（主辦方）")
async def reindex_policy(
    event_id: int, db: DB, user: OrganizerOrAdmin, embedder: EmbedderDep
) -> ReindexOut:
    event = await db.get(Event, event_id)
    if event is None:
        raise NotFoundError("event not found")
    if user.role != UserRole.ADMIN and event.organizer_id != user.id:
        raise ForbiddenError("you can only manage your own events")
    count = await index_event_policy(
        db, event_id=event.id, policy_text=event.policy_text, embedder=embedder
    )
    await db.commit()
    return ReindexOut(event_id=event.id, chunks=count)
