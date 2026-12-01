from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.db.models import Event, Ticket, TicketStatus, TicketType, User, UserRole
from app.services.audit import add_audit_log


async def verify_ticket(db: AsyncSession, *, ticket_code: str, staff: User) -> datetime:
    """核銷：條件式原子更新，保證同一張票只會成功核銷一次。回傳核銷時間。"""

    # 權限：ORGANIZER 只能核銷自己活動的票；STAFF / ADMIN 可核銷任何活動
    organizer_id = await db.scalar(
        select(Event.organizer_id)
        .join(TicketType, TicketType.event_id == Event.id)
        .join(Ticket, Ticket.ticket_type_id == TicketType.id)
        .where(Ticket.ticket_code == ticket_code)
    )
    if organizer_id is None:
        raise NotFoundError("ticket not found")
    if staff.role == UserRole.ORGANIZER and organizer_id != staff.id:
        raise ForbiddenError("organizers can only verify tickets of their own events")

    # 只有 UNUSED 的票會被更新；兩個人同時掃同一張票，只有一個人拿得到 RETURNING 的結果
    used_at = await db.scalar(
        update(Ticket)
        .where(Ticket.ticket_code == ticket_code, Ticket.status == TicketStatus.UNUSED)
        .values(status=TicketStatus.USED, used_at=func.now(), verified_by=staff.id)
        .returning(Ticket.used_at)
    )
    if used_at is None:
        row = (
            await db.execute(
                select(Ticket.status, Ticket.used_at).where(Ticket.ticket_code == ticket_code)
            )
        ).one()
        raise ConflictError(
            f"ticket is {row.status.value}",
            details={"status": row.status.value, "used_at": _iso(row.used_at)},
        )

    add_audit_log(
        db,
        actor_id=staff.id,
        action="ticket.verified",
        target_type="ticket",
        target_id=ticket_code,
    )
    await db.commit()
    return used_at


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None
