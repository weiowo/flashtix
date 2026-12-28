from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.core.errors import ConflictError, UnauthorizedError
from app.core.rate_limit import (
    SlidingWindowLimiter,
    client_ip,
    get_login_limiter,
    get_register_limiter,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User, UserRole
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    data: RegisterIn,
    db: DB,
    request: Request,
    limiter: Annotated[SlidingWindowLimiter, Depends(get_register_limiter)],
) -> UserOut:
    # 依 IP 限流：前端「一鍵試玩」會自動註冊訪客帳號，避免被腳本拿來灌帳號
    limiter.hit(client_ip(request))
    # 自行註冊一律是 USER；ORGANIZER / STAFF / ADMIN 由管理員指派（避免自己升權）
    user = User(
        email=data.email.lower(), password_hash=hash_password(data.password), role=UserRole.USER
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        raise ConflictError("email already registered") from exc
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/login")
async def login(
    data: LoginIn,
    db: DB,
    request: Request,
    limiter: Annotated[SlidingWindowLimiter, Depends(get_login_limiter)],
) -> TokenOut:
    # 在查資料庫與 argon2（刻意很慢）之前就擋：防暴力猜密碼，也防被拿來耗盡 CPU
    limiter.hit(client_ip(request))
    user = await db.scalar(select(User).where(User.email == data.email.lower()))
    # 帳號不存在與密碼錯誤回同一個訊息，避免被用來探測哪些 email 有註冊
    if user is None or not verify_password(data.password, user.password_hash):
        raise UnauthorizedError("incorrect email or password")
    return TokenOut(access_token=create_access_token(user.id, user.role.value))


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
