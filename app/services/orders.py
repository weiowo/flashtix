"""搶購下單與逾時釋放：整個系統最需要「確定性」的地方。

防超賣的三道防線：
1. 原子條件更新：UPDATE ... SET available = available - :qty WHERE available >= :qty
   「檢查」和「扣減」在同一條 SQL 裡完成，沒有讀-改-寫的空窗。
2. 單一 transaction：任何一個票種扣不到，整筆訂單（含先前已扣的票種）全部 rollback。
3. 資料庫 CHECK (available_quantity >= 0)：即使程式寫錯，資料庫也會拒絕。
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.db.models import (
    Event,
    EventStatus,
    Order,
    OrderItem,
    OrderStatus,
    TicketType,
    User,
)
from app.schemas import OrderCreate
from app.services.audit import add_audit_log

# 這些狀態的訂單「佔用」了購買額度
_COUNTED_STATUSES = (OrderStatus.PENDING, OrderStatus.PAID)


async def get_order_with_items(db: AsyncSession, order_id: int) -> Order | None:
    stmt = select(Order).where(Order.id == order_id).options(selectinload(Order.items))
    return await db.scalar(stmt)


def _same_payload(order: Order, data: OrderCreate) -> bool:
    existing = {(i.ticket_type_id, i.quantity) for i in order.items}
    requested = {(i.ticket_type_id, i.quantity) for i in data.items}
    return order.event_id == data.event_id and existing == requested


async def _find_by_idempotency_key(db: AsyncSession, user_id: int, key: str) -> Order | None:
    stmt = (
        select(Order)
        .where(Order.user_id == user_id, Order.idempotency_key == key)
        .options(selectinload(Order.items))
    )
    return await db.scalar(stmt)


async def create_order(
    db: AsyncSession, *, user: User, data: OrderCreate, idempotency_key: str
) -> tuple[Order, bool]:
    """回傳 (order, created)。created=False 代表命中冪等鍵、回傳既有訂單。"""
    now = datetime.now(UTC)

    # (0) 鎖住「這個使用者」這一列：同一使用者的下單請求在此排隊（不同使用者互不影響）。
    #     這讓「冪等鍵檢查」與「個人購買上限檢查」不會因為同一人連點而出現競態。
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())

    # (1) 冪等：同一個 key 已經建過單 → 直接回傳原訂單，不再扣庫存
    existing = await _find_by_idempotency_key(db, user.id, idempotency_key)
    if existing is not None:
        if not _same_payload(existing, data):
            raise UnprocessableError("Idempotency-Key was already used with a different payload")
        # 這次沒有寫入任何東西，commit 只是結束 transaction、釋放使用者鎖。
        # （不用 rollback：rollback 會讓已載入的物件全部過期，之後讀屬性會觸發查詢而出錯）
        await db.commit()
        return existing, False

    # (2) 驗證活動
    event = await db.get(Event, data.event_id)
    if event is None:
        raise NotFoundError("event not found")
    if event.status != EventStatus.PUBLISHED:
        raise ConflictError("event is not on sale")

    # (3) 驗證票種：屬於這個活動、在開賣時間內
    ids = sorted(i.ticket_type_id for i in data.items)
    rows = await db.scalars(select(TicketType).where(TicketType.id.in_(ids)))
    ticket_types = {tt.id: tt for tt in rows}
    for item in data.items:
        tt = ticket_types.get(item.ticket_type_id)
        if tt is None or tt.event_id != event.id:
            raise NotFoundError(f"ticket type {item.ticket_type_id} not found in this event")
        if not (tt.sale_starts_at <= now < tt.sale_ends_at):
            raise ConflictError(f"ticket type {tt.id} is not on sale now")
        # 快速失敗（fast-fail）：用「不加鎖的讀取」先看一眼庫存，已經賣完就直接 409，
        # 不必去排隊搶熱門列的鎖。這只是優化、不是防超賣的保證：
        # 讀到的值可能過時，真正的判斷仍是下面 (5) 的原子條件更新。
        # 放在冪等檢查 (1) 之後：已成功的訂單重送時，即使現在賣完了也要拿回原訂單。
        if tt.available_quantity < item.quantity:
            raise ConflictError(
                f"ticket type {tt.id} is sold out", details={"ticket_type_id": tt.id}
            )

    # (4) 個人購買上限：已佔用（PENDING + PAID）+ 這次 <= max_per_user
    bought_rows = await db.execute(
        select(OrderItem.ticket_type_id, func.coalesce(func.sum(OrderItem.quantity), 0))
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            Order.user_id == user.id,
            Order.status.in_(_COUNTED_STATUSES),
            OrderItem.ticket_type_id.in_(ids),
        )
        .group_by(OrderItem.ticket_type_id)
    )
    bought = {tt_id: qty for tt_id, qty in bought_rows.all()}
    for item in data.items:
        tt = ticket_types[item.ticket_type_id]
        if bought.get(tt.id, 0) + item.quantity > tt.max_per_user:
            raise ConflictError(
                f"exceeds max_per_user ({tt.max_per_user}) for ticket type {tt.id}",
                details={"already_bought": bought.get(tt.id, 0)},
            )

    # (5) 原子扣庫存。依 id 排序扣，讓所有 transaction 以相同順序鎖票種列，避免死結（deadlock）。
    quantities = {i.ticket_type_id: i.quantity for i in data.items}
    total = Decimal("0")
    order_items: list[OrderItem] = []
    for tt_id in ids:
        qty = quantities[tt_id]
        result = await db.execute(
            update(TicketType)
            .where(TicketType.id == tt_id, TicketType.available_quantity >= qty)
            .values(available_quantity=TicketType.available_quantity - qty)
            .returning(TicketType.price)
        )
        price = result.scalar_one_or_none()
        if price is None:  # 影響 0 列 = 庫存不足
            raise ConflictError(
                f"ticket type {tt_id} is sold out", details={"ticket_type_id": tt_id}
            )
        total += price * qty
        order_items.append(OrderItem(ticket_type_id=tt_id, quantity=qty, unit_price=price))

    # (6) 建立訂單
    order = Order(
        user_id=user.id,
        event_id=event.id,
        idempotency_key=idempotency_key,
        total_amount=total,
        status=OrderStatus.PENDING,
        expires_at=now + timedelta(minutes=get_settings().order_ttl_minutes),
        items=order_items,
    )
    db.add(order)
    try:
        await db.flush()  # 送出 INSERT 拿到 order.id（還沒 commit）
    except IntegrityError as exc:  # 理論上 (0) 的鎖已擋掉；這是 UNIQUE 約束的保底
        raise ConflictError("duplicate Idempotency-Key") from exc

    add_audit_log(
        db,
        actor_id=user.id,
        action="order.created",
        target_type="order",
        target_id=order.id,
        diff={"total_amount": str(total), "items": [[t, quantities[t]] for t in ids]},
    )
    await db.commit()
    return order, True


async def release_expired_orders(db: AsyncSession, *, batch_size: int = 500) -> list[int]:
    """把逾時未付的 PENDING 訂單轉成 EXPIRED 並加回庫存。回傳處理到的訂單 id。

    FOR UPDATE SKIP LOCKED：
    - 多個 worker 同時跑：各自拿到不同的訂單，不會重複處理
    - 某張訂單正被 webhook 鎖著付款中：直接跳過，下一輪再看（屆時它已是 PAID 就不會被選到）
    """
    result = await db.execute(
        text(
            """
            UPDATE orders SET status = 'EXPIRED'
            WHERE id IN (
                SELECT id FROM orders
                WHERE status = 'PENDING' AND expires_at < now()
                ORDER BY expires_at
                LIMIT :batch
                FOR UPDATE SKIP LOCKED
            )
            RETURNING id
            """
        ),
        {"batch": batch_size},
    )
    order_ids = [row[0] for row in result.all()]
    if not order_ids:
        await db.rollback()
        return []

    # 一次把所有過期訂單的數量按票種加總後加回（依票種 id 排序鎖定，避免死結）
    await db.execute(
        text(
            """
            UPDATE ticket_types AS tt
            SET available_quantity = tt.available_quantity + s.qty
            FROM (
                SELECT ticket_type_id, SUM(quantity) AS qty
                FROM order_items
                WHERE order_id = ANY(:ids)
                GROUP BY ticket_type_id
                ORDER BY ticket_type_id
            ) AS s
            WHERE tt.id = s.ticket_type_id
            """
        ),
        {"ids": order_ids},
    )
    for order_id in order_ids:
        add_audit_log(
            db,
            actor_id=None,
            action="order.expired",
            target_type="order",
            target_id=order_id,
            diff={"status": ["PENDING", "EXPIRED"]},
        )
    await db.commit()
    return order_ids
