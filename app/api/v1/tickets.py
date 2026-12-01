from fastapi import APIRouter

from app.api.deps import DB, Verifier
from app.db.models import TicketStatus
from app.schemas import VerifyOut
from app.services.tickets import verify_ticket

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post("/{ticket_code}/verify")
async def verify(ticket_code: str, db: DB, staff: Verifier) -> VerifyOut:
    used_at = await verify_ticket(db, ticket_code=ticket_code, staff=staff)
    return VerifyOut(ticket_code=ticket_code, status=TicketStatus.USED, used_at=used_at)
