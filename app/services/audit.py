from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.request_id import get_request_id
from app.db.models import AuditLog


def add_audit_log(
    db: AsyncSession,
    *,
    actor_id: int | None,
    action: str,
    target_type: str,
    target_id: int | str,
    diff: dict[str, Any] | None = None,
) -> None:
    """加進同一個 transaction：業務變更與稽核紀錄「一起成功、一起失敗」。"""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            diff_json=diff,
            request_id=get_request_id(),
        )
    )
