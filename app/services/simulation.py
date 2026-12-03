"""搶票模擬器：在伺服器上「真的」讓 N 個買家同時搶 M 張票，回傳每個人的結果與時間點。

不是動畫造假：每個買家都走跟正式下單完全相同的 create_order()（原子條件更新、交易、
冪等檢查），對真實的 Postgres 同時送出。前端拿到結果後，依照真實的時間點重播動畫。

沙盒設計：
- 每次模擬建立一個臨時活動與臨時買家帳號，跑完立刻刪除，不會留在資料庫
- 同一個應用程序同一時間只允許一個模擬（asyncio 鎖），並限制同時使用的 DB 連線數，避免拖慢真實使用者
- 人數與票數有上限
"""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select

from app.core.errors import AppError, ConflictError, TooManyRequestsError
from app.db.models import AuditLog, Event, EventStatus, Order, TicketType, User, UserRole
from app.db.session import SessionLocal
from app.schemas import OrderCreate, OrderItemIn
from app.services.orders import create_order

MAX_BUYERS = 300
MAX_TICKETS = 100
DB_CONCURRENCY = 20  # 模擬最多同時佔用的 DB 連線數（連線池共 30 條，留給真實使用者）

_running = asyncio.Lock()

# 沙盒帳號的 email 樣式。用「主辦方是沙盒帳號」辨識模擬活動，比比對標題可靠
SANDBOX_EMAIL_LIKE = "sim-%@sim.flashtix.local"


def not_sandbox_event():
    """查詢條件：排除模擬用的臨時活動（活動列表、AI 客服、營運指標都不該看到它）。"""
    return Event.organizer_id.not_in(select(User.id).where(User.email.like(SANDBOX_EMAIL_LIKE)))


@dataclass
class Attempt:
    buyer: int
    outcome: str  # success / sold_out / replayed / error
    start_ms: float
    end_ms: float


@dataclass
class SimulationResult:
    buyers: int
    tickets: int
    double_click: bool
    attempts: list[Attempt] = field(default_factory=list)
    duration_ms: float = 0.0
    orders_created: int = 0
    stock_left: int = 0
    max_orders_per_buyer: int = 0

    @property
    def counts(self) -> dict[str, int]:
        out = {"success": 0, "sold_out": 0, "replayed": 0, "error": 0}
        for a in self.attempts:
            out[a.outcome] += 1
        return out

    @property
    def oversold(self) -> int:
        """賣出的張數超過票數多少（正確的系統永遠是 0）。"""
        return max(0, self.orders_created - self.tickets)


async def run_flash_sale(*, buyers: int, tickets: int, double_click: bool) -> SimulationResult:
    if _running.locked():
        raise TooManyRequestsError("已經有一場模擬正在進行，請稍後再試")
    async with _running:
        await purge_leftovers()  # 上一場若中途遇到重啟，這裡把殘留資料清掉
        run_id = uuid.uuid4().hex[:10]
        event_id, tt_id, users = await _setup(run_id, buyers, tickets)
        try:
            return await _fire(event_id, tt_id, users, tickets, double_click)
        finally:
            await _cleanup([event_id], [u.id for u in users])


async def _setup(run_id: str, buyers: int, tickets: int) -> tuple[int, int, list[User]]:
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        organizer = User(
            email=f"sim-{run_id}-org@sim.flashtix.local", password_hash="!", role=UserRole.ORGANIZER
        )
        users = [
            User(
                email=f"sim-{run_id}-{i}@sim.flashtix.local", password_hash="!", role=UserRole.USER
            )
            for i in range(buyers)
        ]
        db.add_all([organizer, *users])
        await db.flush()
        event = Event(
            organizer_id=organizer.id,
            title=f"[模擬] 搶票 {run_id}",
            status=EventStatus.PUBLISHED,
            starts_at=now + timedelta(days=1),
            ends_at=now + timedelta(days=1, hours=2),
        )
        db.add(event)
        await db.flush()
        tt = TicketType(
            event_id=event.id,
            name="模擬票",
            price=Decimal("1000"),
            total_quantity=tickets,
            available_quantity=tickets,
            max_per_user=1,
            sale_starts_at=now - timedelta(minutes=1),
            sale_ends_at=now + timedelta(hours=1),
        )
        db.add(tt)
        await db.commit()
        users.append(organizer)  # 一起清掉
        return event.id, tt.id, users


async def _fire(
    event_id: int, tt_id: int, users: list[User], tickets: int, double_click: bool
) -> SimulationResult:
    buyers = users[:-1]  # 最後一個是主辦方
    data = OrderCreate(event_id=event_id, items=[OrderItemIn(ticket_type_id=tt_id, quantity=1)])
    gate = asyncio.Event()
    db_slots = asyncio.Semaphore(DB_CONCURRENCY)
    result = SimulationResult(buyers=len(buyers), tickets=tickets, double_click=double_click)
    t0 = 0.0

    async def attempt(index: int, user: User, key: str) -> None:
        await gate.wait()  # 所有人都準備好後同時放行
        start = (time.perf_counter() - t0) * 1000
        try:
            async with db_slots, SessionLocal() as db:
                try:
                    _, created = await create_order(db, user=user, data=data, idempotency_key=key)
                    outcome = "success" if created else "replayed"
                except ConflictError:
                    await db.rollback()
                    outcome = "sold_out"
                except AppError:
                    await db.rollback()
                    outcome = "error"
        except Exception:
            # 一筆請求失敗不能讓 gather 提早返回，否則 finally 可能在其他
            # 買家尚未完成下單時就刪除沙盒資料。
            outcome = "error"
        end = (time.perf_counter() - t0) * 1000
        result.attempts.append(Attempt(index, outcome, round(start, 1), round(end, 1)))

    tasks = []
    for i, user in enumerate(buyers):
        key = f"sim-{uuid.uuid4()}"
        tasks.append(asyncio.create_task(attempt(i, user, key)))
        if double_click:  # 同一個人、同一個 Idempotency-Key 連點第二下
            tasks.append(asyncio.create_task(attempt(i, user, key)))
    await asyncio.sleep(0)  # 讓所有 task 都卡在 gate 前面
    t0 = time.perf_counter()
    gate.set()
    await asyncio.gather(*tasks)
    result.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
    result.attempts.sort(key=lambda a: a.end_ms)

    # 回資料庫驗證，不相信程式自己的計數
    async with SessionLocal() as db:
        result.stock_left = await db.scalar(
            select(TicketType.available_quantity).where(TicketType.id == tt_id)
        )
        result.orders_created = await db.scalar(
            select(func.count()).select_from(Order).where(Order.event_id == event_id)
        )
        per_buyer = (
            select(func.count().label("n"))
            .select_from(Order)
            .where(Order.event_id == event_id)
            .group_by(Order.user_id)
            .subquery()
        )
        result.max_orders_per_buyer = await db.scalar(
            select(func.coalesce(func.max(per_buyer.c.n), 0))
        )
    return result


async def purge_leftovers() -> None:
    """清掉先前沒清乾淨的沙盒資料。只能在持有 _running 鎖時呼叫。"""
    async with SessionLocal() as db:
        user_ids = list(
            await db.scalars(select(User.id).where(User.email.like(SANDBOX_EMAIL_LIKE)))
        )
        if not user_ids:
            return
        event_ids = list(await db.scalars(select(Event.id).where(Event.organizer_id.in_(user_ids))))
    await _cleanup(event_ids, user_ids)


async def _cleanup(event_ids: list[int], user_ids: list[int]) -> None:
    """刪掉這次模擬產生的所有資料（順序：先刪會引用別人的）。"""
    async with SessionLocal() as db:
        # 模擬只會產生 order.created 稽核紀錄，actor 一定是沙盒買家
        await db.execute(delete(AuditLog).where(AuditLog.actor_id.in_(user_ids)))
        # order_items 設了 ON DELETE CASCADE，會連帶刪除
        await db.execute(delete(Order).where(Order.event_id.in_(event_ids)))
        await db.execute(delete(TicketType).where(TicketType.event_id.in_(event_ids)))
        await db.execute(delete(Event).where(Event.id.in_(event_ids)))
        await db.execute(delete(User).where(User.id.in_(user_ids)))
        await db.commit()
