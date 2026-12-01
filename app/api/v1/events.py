from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import DB, OrganizerOrAdmin
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.db.models import Event, EventStatus, TicketType, User, UserRole
from app.schemas import (
    EventCreate,
    EventOut,
    EventUpdate,
    TicketTypeCreate,
    TicketTypeOut,
)
from app.services.audit import add_audit_log

router = APIRouter(prefix="/events", tags=["events"])


async def _get_owned_event(db: DB, event_id: int, user: User) -> Event:
    event = await db.get(Event, event_id)
    if event is None:
        raise NotFoundError("event not found")
    if user.role != UserRole.ADMIN and event.organizer_id != user.id:
        raise ForbiddenError("you can only manage your own events")
    return event


# ---------- 公開查詢 ----------


@router.get("")
async def list_events(db: DB) -> list[EventOut]:
    rows = await db.scalars(
        select(Event).where(Event.status == EventStatus.PUBLISHED).order_by(Event.starts_at)
    )
    return [EventOut.model_validate(e) for e in rows]


@router.get("/{event_id}")
async def get_event(event_id: int, db: DB) -> EventOut:
    event = await db.get(Event, event_id)
    if event is None or event.status == EventStatus.DRAFT:  # 草稿不公開
        raise NotFoundError("event not found")
    return EventOut.model_validate(event)


@router.get("/{event_id}/ticket-types")
async def list_ticket_types(event_id: int, db: DB) -> list[TicketTypeOut]:
    event = await db.get(Event, event_id)
    if event is None or event.status == EventStatus.DRAFT:
        raise NotFoundError("event not found")
    rows = await db.scalars(
        select(TicketType).where(TicketType.event_id == event_id).order_by(TicketType.id)
    )
    return [TicketTypeOut.model_validate(t) for t in rows]


# ---------- 主辦方管理 ----------


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_event(data: EventCreate, db: DB, user: OrganizerOrAdmin) -> EventOut:
    event = Event(organizer_id=user.id, **data.model_dump())
    db.add(event)
    await db.flush()
    add_audit_log(
        db, actor_id=user.id, action="event.created", target_type="event", target_id=event.id
    )
    await db.commit()
    await db.refresh(event)
    return EventOut.model_validate(event)


@router.patch("/{event_id}")
async def update_event(
    event_id: int, data: EventUpdate, db: DB, user: OrganizerOrAdmin
) -> EventOut:
    event = await _get_owned_event(db, event_id, user)
    changes = data.model_dump(exclude_unset=True)  # 只更新有傳的欄位
    for field, value in changes.items():
        setattr(event, field, value)
    add_audit_log(
        db,
        actor_id=user.id,
        action="event.updated",
        target_type="event",
        target_id=event.id,
        diff={"fields": sorted(changes)},
    )
    await db.commit()
    await db.refresh(event)
    return EventOut.model_validate(event)


@router.post("/{event_id}/publish")
async def publish_event(event_id: int, db: DB, user: OrganizerOrAdmin) -> EventOut:
    event = await _get_owned_event(db, event_id, user)
    if event.status != EventStatus.DRAFT:
        raise ConflictError(f"event is already {event.status.value}")
    has_ticket_types = await db.scalar(
        select(TicketType.id).where(TicketType.event_id == event.id).limit(1)
    )
    if has_ticket_types is None:
        raise ConflictError("add at least one ticket type before publishing")
    event.status = EventStatus.PUBLISHED
    add_audit_log(
        db,
        actor_id=user.id,
        action="event.published",
        target_type="event",
        target_id=event.id,
        diff={"status": ["DRAFT", "PUBLISHED"]},
    )
    await db.commit()
    await db.refresh(event)
    return EventOut.model_validate(event)


@router.post("/{event_id}/ticket-types", status_code=status.HTTP_201_CREATED)
async def create_ticket_type(
    event_id: int, data: TicketTypeCreate, db: DB, user: OrganizerOrAdmin
) -> TicketTypeOut:
    event = await _get_owned_event(db, event_id, user)
    if event.status != EventStatus.DRAFT:
        # 開賣後再加票種會影響已在搶的人；這裡先簡單禁止
        raise ConflictError("ticket types can only be added while the event is a draft")
    tt = TicketType(
        event_id=event.id,
        available_quantity=data.total_quantity,  # 一開始全部可售
        **data.model_dump(),
    )
    db.add(tt)
    await db.flush()
    add_audit_log(
        db,
        actor_id=user.id,
        action="ticket_type.created",
        target_type="ticket_type",
        target_id=tt.id,
    )
    await db.commit()
    await db.refresh(tt)
    return TicketTypeOut.model_validate(tt)
