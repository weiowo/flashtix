"""搶購壓測：很多人同時搶少量的票，驗證「不超賣」並量測延遲。

用法（先啟動 API：uv run uvicorn app.main:app，或 docker compose --profile app up -d）：
  uv run python -m scripts.load_test                              # 500 人搶 100 張
  uv run python -m scripts.load_test --buyers 1000 --tickets 50 --double-click

流程：
  1. 直接在資料庫建立一個開賣中的活動，以及 N 個買家帳號（準備工作不計入壓測）
  2. 所有買家「同時」對 API 送出下單請求（--double-click：每人用同一個 Idempotency-Key 連送兩次）
  3. 統計 HTTP 狀態碼、延遲分佈、吞吐量
  4. 回資料庫驗證：成功訂單數 == 票數、剩餘庫存 == 0、沒有人買到兩張

注意：腳本與 API 要連同一個資料庫、用同一個 JWT_SECRET（都讀同一份 .env）。
"""

import argparse
import asyncio
import statistics
import time
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import aiohttp
import httpx
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.db.models import Event, EventStatus, Order, OrderItem, TicketType, User, UserRole
from app.db.session import SessionLocal, engine


async def setup(buyers: int, tickets: int) -> tuple[int, int, list[str]]:
    run_id = uuid.uuid4().hex[:8]
    now = datetime.now(UTC)
    async with SessionLocal() as db:
        org = User(
            email=f"lt-org-{run_id}@loadtest.local", password_hash="x", role=UserRole.ORGANIZER
        )
        users = [
            User(email=f"lt-{run_id}-{i}@loadtest.local", password_hash="x", role=UserRole.USER)
            for i in range(buyers)
        ]
        db.add_all([org, *users])
        await db.flush()
        event = Event(
            organizer_id=org.id,
            title=f"Load test {run_id}",
            status=EventStatus.PUBLISHED,
            starts_at=now + timedelta(days=7),
            ends_at=now + timedelta(days=7, hours=2),
        )
        db.add(event)
        await db.flush()
        tt = TicketType(
            event_id=event.id,
            name="GA",
            price=Decimal("1000"),
            total_quantity=tickets,
            available_quantity=tickets,
            max_per_user=1,
            sale_starts_at=now - timedelta(minutes=1),
            sale_ends_at=now + timedelta(days=1),
        )
        db.add(tt)
        await db.commit()
        tokens = [create_access_token(u.id, u.role.value) for u in users]
        return event.id, tt.id, tokens


async def fire(
    base_url: str,
    event_id: int,
    tt_id: int,
    tokens: list[str],
    double_click: bool,
    connections: int,
):
    results: list[tuple[int, float]] = []
    start = asyncio.Event()
    # 用 aiohttp 當壓測 client：httpx 的連線池在數百個同時請求下會變成瓶頸，
    # 量到的是 client 的速度而不是 API 的（實測 /health 只有 77 req/s，ab 量到 8,500+）。
    # 同時連線數有上限：macOS 預設每個程序只能開 256 個檔案；
    # 100 條仍遠多於 API 的 DB 連線池（30），足以製造競爭
    connector = aiohttp.TCPConnector(limit=connections)
    timeout = aiohttp.ClientTimeout(total=60)
    body = {"event_id": event_id, "items": [{"ticket_type_id": tt_id, "quantity": 1}]}

    async with aiohttp.ClientSession(base_url, connector=connector, timeout=timeout) as client:

        async def buy(token: str, key: str) -> None:
            await start.wait()  # 所有請求準備好後同時放行
            t0 = time.perf_counter()
            async with client.post(
                "/api/v1/orders",
                json=body,
                headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
            ) as r:
                await r.read()
                results.append((r.status, (time.perf_counter() - t0) * 1000))

        tasks = []
        for token in tokens:
            key = str(uuid.uuid4())
            tasks.append(asyncio.create_task(buy(token, key)))
            if double_click:  # 同一個人用同一個 key 連點第二次
                tasks.append(asyncio.create_task(buy(token, key)))
        await asyncio.sleep(0.2)
        t_all = time.perf_counter()
        start.set()
        await asyncio.gather(*tasks)
        elapsed = time.perf_counter() - t_all
    return results, elapsed


async def verify(event_id: int, tt_id: int) -> dict:
    async with SessionLocal() as db:
        available = await db.scalar(
            select(TicketType.available_quantity).where(TicketType.id == tt_id)
        )
        orders = await db.scalar(
            select(func.count()).select_from(Order).where(Order.event_id == event_id)
        )
        sold = await db.scalar(
            select(func.coalesce(func.sum(OrderItem.quantity), 0)).where(
                OrderItem.ticket_type_id == tt_id
            )
        )
        # 每個使用者的訂單數 → 取最大值（Postgres 不能直接寫 MAX(COUNT(*))，要用子查詢）
        per_user = (
            select(func.count().label("n"))
            .select_from(Order)
            .where(Order.event_id == event_id)
            .group_by(Order.user_id)
            .subquery()
        )
        max_per_user = await db.scalar(select(func.coalesce(func.max(per_user.c.n), 0)))
    return {"available": available, "orders": orders, "sold": sold, "max_per_user": max_per_user}


def pct(values: list[float], p: float) -> float:
    return statistics.quantiles(values, n=100)[int(p) - 1] if len(values) > 1 else values[0]


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--buyers", type=int, default=500)
    ap.add_argument("--tickets", type=int, default=100)
    ap.add_argument("--double-click", action="store_true", help="每人同一個 key 連送兩次")
    ap.add_argument("--connections", type=int, default=100, help="client 同時連線數")
    args = ap.parse_args()

    async with httpx.AsyncClient() as c:
        (await c.get(f"{args.base_url}/health")).raise_for_status()

    event_id, tt_id, tokens = await setup(args.buyers, args.tickets)
    results, elapsed = await fire(
        args.base_url, event_id, tt_id, tokens, args.double_click, args.connections
    )
    check = await verify(event_id, tt_id)
    await engine.dispose()

    codes = Counter(code for code, _ in results)
    lat = sorted(ms for _, ms in results)
    print(
        f"\n== {args.buyers} 人同時搶 {args.tickets} 張票"
        f"{'（每人連點兩次，同一個 Idempotency-Key）' if args.double_click else ''}"
    )
    print(
        f"  請求數       {len(results)}（{elapsed:.2f} 秒，{len(results) / elapsed:.0f} req/s，"
        f"client 同時連線 {args.connections}）"
    )
    print("  HTTP 狀態    " + "、".join(f"{k}: {v}" for k, v in sorted(codes.items())))
    print(
        f"  延遲 (ms)    p50={pct(lat, 50):.0f}  p95={pct(lat, 95):.0f}  "
        f"p99={pct(lat, 99):.0f}  max={lat[-1]:.0f}"
    )
    print("\n== 資料庫驗證")
    print(f"  成功建立的訂單  {check['orders']}（應為 {args.tickets}）")
    print(f"  賣出張數        {check['sold']}（應為 {args.tickets}）")
    print(f"  剩餘庫存        {check['available']}（應為 0）")
    print(f"  單一使用者最多  {check['max_per_user']} 筆訂單（應為 1）")
    ok = (
        check["orders"] == check["sold"] == args.tickets
        and check["available"] == 0
        and check["max_per_user"] == 1
        and codes.get(500, 0) == 0
    )
    print(f"\n  {'✅ 沒有超賣、沒有重複訂單、沒有 5xx' if ok else '❌ 驗證失敗'}\n")


if __name__ == "__main__":
    asyncio.run(main())
