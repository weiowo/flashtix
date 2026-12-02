import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.cors import add_cors
from app.core.errors import register_error_handlers
from app.core.request_id import RequestIDMiddleware
from app.db.session import engine, get_db
from app.services.scheduler import run_expiry_loop


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """啟動時開排程、關閉時收掉排程並關閉連線池。"""
    settings = get_settings()
    task = None
    if settings.run_scheduler:
        task = asyncio.create_task(run_expiry_loop(settings.expiry_scan_interval_seconds))
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await engine.dispose()


app = FastAPI(title="FlashTix", version="0.1.0", lifespan=lifespan)
app.add_middleware(RequestIDMiddleware)
add_cors(app, get_settings().cors_origin_list)
register_error_handlers(app)
app.include_router(api_router)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """根路徑導向 Swagger UI（/docs），避免部署網址打開是 404。

    RedirectResponse 預設 307：暫時性導向、保留原本的 HTTP method。
    include_in_schema=False：這只是方便用的入口，不出現在 OpenAPI 文件裡。
    """
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db", tags=["system"])
async def health_db(db: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, str]:
    version = await db.scalar(text("SELECT version()"))
    return {"status": "ok", "postgres": str(version)}
