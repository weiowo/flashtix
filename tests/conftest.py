"""測試共用設定。

- 使用獨立的測試資料庫（預設 flashtix_test），絕不碰開發資料庫
- 整個測試只建一次表；每個測試結束後 TRUNCATE 清空資料
- 透過真實 Postgres 執行，才測得到交易、鎖、約束這些 SQLite / mock 測不到的行為
"""

import os

# 必須在 import app 之前設定：app 匯入時就會讀設定、建立 engine
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://flashtix:flashtix@localhost:5434/flashtix_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["APP_ENV"] = "test"
os.environ["RUN_SCHEDULER"] = "false"

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402
from decimal import Decimal  # noqa: E402
from itertools import count  # noqa: E402

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.ai.embeddings import get_embedder  # noqa: E402
from app.ai.gateway import LLMGateway, get_gateway  # noqa: E402
from app.core.rate_limit import (  # noqa: E402
    SlidingWindowLimiter,
    get_login_limiter,
    get_register_limiter,
)
from app.core.security import create_access_token  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.models import Event, EventStatus, TicketType, User, UserRole  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from tests.fakes import FakeEmbedder  # noqa: E402


async def _ensure_database_exists() -> None:
    url = make_url(TEST_DATABASE_URL)
    conn = await asyncpg.connect(
        user=url.username, password=url.password, host=url.host, port=url.port, database="postgres"
    )
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", url.database)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{url.database}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
async def _database() -> AsyncIterator[None]:
    await _ensure_database_exists()
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))  # RAG 的向量欄位
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def fake_embedder() -> Iterator[FakeEmbedder]:
    """所有測試預設用假 embedder：不下載 90 MB 的模型，CI 也跑得快。"""
    embedder = FakeEmbedder()
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield embedder
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture(autouse=True)
def register_limiter() -> Iterator[SlidingWindowLimiter]:
    """每個測試一個全新的註冊限流器：測試之間的註冊次數不會互相累積。"""
    limiter = SlidingWindowLimiter(limit=20, window_seconds=3600)
    app.dependency_overrides[get_register_limiter] = lambda: limiter
    yield limiter
    app.dependency_overrides.pop(get_register_limiter, None)


@pytest.fixture(autouse=True)
def login_limiter() -> Iterator[SlidingWindowLimiter]:
    """每個測試一個全新的登入限流器。"""
    limiter = SlidingWindowLimiter(limit=30, window_seconds=900)
    app.dependency_overrides[get_login_limiter] = lambda: limiter
    yield limiter
    app.dependency_overrides.pop(get_login_limiter, None)


@pytest.fixture
def use_gateway() -> Iterator[Callable[..., LLMGateway]]:
    """換上指定的（假）provider：use_gateway(cloud=FakeProvider(...), local=...)"""

    def _install(*, cloud=None, local=None, budget=1.0, per_minute=100, per_day=1000) -> LLMGateway:
        gw = LLMGateway(
            cloud=cloud,
            local=local,
            daily_budget_usd=budget,
            user_requests_per_minute=per_minute,
            user_requests_per_day=per_day,
        )
        app.dependency_overrides[get_gateway] = lambda: gw
        return gw

    yield _install
    app.dependency_overrides.pop(get_gateway, None)


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------- 資料工廠


@dataclass
class Actor:
    user: User
    headers: dict[str, str]

    @property
    def id(self) -> int:
        return self.user.id


_seq = count(1)


@pytest.fixture
def make_user() -> Callable[..., Awaitable[Actor]]:
    async def _make(role: UserRole = UserRole.USER) -> Actor:
        async with SessionLocal() as db:
            user = User(
                email=f"{role.value.lower()}{next(_seq)}@test.dev",
                # 測試不需要真的 argon2（很慢）；只有 auth 測試會走真的雜湊
                password_hash="not-a-real-hash",
                role=role,
            )
            db.add(user)
            await db.commit()
        token = create_access_token(user.id, role.value)
        return Actor(user=user, headers={"Authorization": f"Bearer {token}"})

    return _make


@dataclass
class SaleSetup:
    event: Event
    ticket_types: list[TicketType]
    organizer: Actor


@pytest.fixture
def make_event_on_sale(
    make_user: Callable[..., Awaitable[Actor]],
) -> Callable[..., Awaitable[SaleSetup]]:
    async def _make(
        *ticket_specs: tuple[int, str, int],  # (數量, 價格, 每人上限)
        status: EventStatus = EventStatus.PUBLISHED,
        organizer: Actor | None = None,
    ) -> SaleSetup:
        organizer = organizer or await make_user(UserRole.ORGANIZER)
        specs = ticket_specs or ((10, "1000", 4),)
        now = datetime.now(UTC)
        async with SessionLocal() as db:
            event = Event(
                organizer_id=organizer.id,
                title="Test Event",
                status=status,
                starts_at=now + timedelta(days=7),
                ends_at=now + timedelta(days=7, hours=2),
            )
            db.add(event)
            await db.flush()
            tts = [
                TicketType(
                    event_id=event.id,
                    name=f"T{i}",
                    price=Decimal(price),
                    total_quantity=qty,
                    available_quantity=qty,
                    max_per_user=max_per_user,
                    sale_starts_at=now - timedelta(hours=1),
                    sale_ends_at=now + timedelta(days=1),
                )
                for i, (qty, price, max_per_user) in enumerate(specs)
            ]
            db.add_all(tts)
            await db.commit()
        return SaleSetup(event=event, ticket_types=tts, organizer=organizer)

    return _make
