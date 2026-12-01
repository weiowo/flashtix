"""背景排程：每 N 秒執行一次逾時釋放。

用最簡單的 asyncio 迴圈實作（跟 API 同一個程序）。多個 API 實例同時跑也安全，
因為 release_expired_orders 用了 FOR UPDATE SKIP LOCKED。
之後若要把排程拆成獨立 worker（arq / Celery），只需搬走這個迴圈，service 不用改。
"""

import asyncio
import logging

from app.db.session import SessionLocal
from app.services.orders import release_expired_orders

logger = logging.getLogger(__name__)


async def run_expiry_loop(interval_seconds: int) -> None:
    while True:
        try:
            async with SessionLocal() as db:
                released = await release_expired_orders(db)
            if released:
                logger.info("released %d expired orders", len(released))
        except asyncio.CancelledError:
            raise
        except Exception:  # 單次失敗不能讓整個排程停掉
            logger.exception("expiry job failed")
        await asyncio.sleep(interval_seconds)
