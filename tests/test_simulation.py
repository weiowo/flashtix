"""搶票模擬器：真實交易不超賣，而且跑完不留任何沙盒資料。"""

import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.ai.agent import AgentTools
from app.api.v1.demo import get_simulation_limiter
from app.core.rate_limit import SlidingWindowLimiter
from app.db.models import AuditLog, Event, Order, OrderItem, TicketType, User
from app.db.session import SessionLocal
from app.main import app
from app.services import simulation
from app.services.analytics import event_metrics
from tests.fakes import FakeEmbedder


@pytest.fixture(autouse=True)
def generous_limiter():
    app.dependency_overrides[get_simulation_limiter] = lambda: SlidingWindowLimiter(100, 60)
    yield
    app.dependency_overrides.pop(get_simulation_limiter, None)


async def _count(model) -> int:
    async with SessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(model))


async def _simulate(client: AsyncClient, **body):
    return await client.post("/api/v1/demo/flash-sale", json=body)


async def test_no_oversell_and_db_verified(client: AsyncClient) -> None:
    r = await _simulate(client, buyers=120, tickets=15)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["counts"] == {"success": 15, "sold_out": 105, "replayed": 0, "error": 0}
    assert (body["orders_created"], body["stock_left"], body["oversold"]) == (15, 0, 0)
    assert body["max_orders_per_buyer"] == 1
    assert len(body["attempts"]) == 120
    assert all(a["end_ms"] >= a["start_ms"] >= 0 for a in body["attempts"])


async def test_double_click_creates_one_order_per_buyer(client: AsyncClient) -> None:
    r = await _simulate(client, buyers=60, tickets=10, double_click=True)

    body = r.json()
    assert body["requests"] == 120
    assert body["counts"]["success"] == 10
    assert body["counts"]["replayed"] == 10  # 成功的人連點的第二下拿回同一張訂單
    assert body["orders_created"] == 10
    assert body["max_orders_per_buyer"] == 1


async def test_sandbox_data_is_removed(client: AsyncClient, make_user) -> None:
    real_user = await make_user()  # 模擬不能動到真實資料
    before = {m: await _count(m) for m in (User, Event, TicketType, Order, OrderItem, AuditLog)}

    await _simulate(client, buyers=40, tickets=5)

    after = {m: await _count(m) for m in (User, Event, TicketType, Order, OrderItem, AuditLog)}
    assert after == before
    async with SessionLocal() as db:
        assert await db.get(User, real_user.id) is not None


async def test_only_one_simulation_at_a_time(client: AsyncClient) -> None:
    async with simulation._running:  # 模擬另一場正在跑
        r = await _simulate(client, buyers=20, tickets=5)
    assert r.status_code == 429


async def test_input_limits(client: AsyncClient) -> None:
    assert (await _simulate(client, buyers=5000, tickets=10)).status_code == 422
    assert (await _simulate(client, buyers=20, tickets=20)).status_code == 422  # 票不能比人多


async def test_rate_limited_per_ip(client: AsyncClient) -> None:
    app.dependency_overrides[get_simulation_limiter] = lambda: limiter
    limiter = SlidingWindowLimiter(1, 60, message="模擬次數太多")

    first = await _simulate(client, buyers=20, tickets=5)
    second = await _simulate(client, buyers=20, tickets=5)

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["message"] == "模擬次數太多"


async def test_concurrent_requests_do_not_overlap(client: AsyncClient) -> None:
    results = await asyncio.gather(
        _simulate(client, buyers=30, tickets=5), _simulate(client, buyers=30, tickets=5)
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 429]


async def test_sandbox_event_is_hidden_from_public_listings(client: AsyncClient, make_user) -> None:
    """模擬進行中，臨時活動不能出現在訪客的首頁、AI 客服或營運指標裡。"""
    event_id, _, _ = await simulation._setup("hidden", buyers=3, tickets=1)
    user = await make_user()

    assert (await client.get("/api/v1/events")).json() == []
    async with SessionLocal() as db:
        assert await AgentTools(db, user.user, FakeEmbedder()).call("list_events", {}) == []
        assert await event_metrics(db) == []
        assert await db.get(Event, event_id) is not None  # 它確實存在，只是被排除


async def test_leftovers_from_an_interrupted_run_are_purged(client: AsyncClient) -> None:
    await simulation._setup("stale", buyers=3, tickets=1)  # 模擬「跑到一半伺服器重啟」

    assert (await _simulate(client, buyers=20, tickets=5)).status_code == 200

    assert await _count(Event) == 0
    assert await _count(User) == 0
