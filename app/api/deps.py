"""FastAPI 依賴：DB session、目前使用者、角色權限（RBAC）。"""

from collections.abc import Awaitable, Callable
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.models import User, UserRole
from app.db.session import get_db

DB = Annotated[AsyncSession, Depends(get_db)]

# auto_error=False：自己丟統一格式的 401，而不是 FastAPI 預設的 403
_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    db: DB,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise UnauthorizedError("missing bearer token")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise UnauthorizedError("invalid or expired token") from exc

    # 每次都回資料庫查：角色被調整或帳號被刪除時，舊 token 立刻失效
    user = await db.get(User, user_id)
    if user is None:
        raise UnauthorizedError("user no longer exists")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: UserRole) -> Callable[..., Awaitable[User]]:
    """用法：user: Annotated[User, Depends(require_roles(UserRole.STAFF, UserRole.ADMIN))]"""

    async def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise ForbiddenError(f"requires role: {', '.join(r.value for r in roles)}")
        return user

    return checker


OrganizerOrAdmin = Annotated[User, Depends(require_roles(UserRole.ORGANIZER, UserRole.ADMIN))]
Verifier = Annotated[
    User, Depends(require_roles(UserRole.STAFF, UserRole.ORGANIZER, UserRole.ADMIN))
]
