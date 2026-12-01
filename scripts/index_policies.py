"""為所有活動（重新）建立政策文件的向量索引。

用法：uv run python -m scripts.index_policies
時機：第一次部署、換 embedding 模型、或建立活動時 embedding 失敗之後。
"""

import asyncio
import time

from sqlalchemy import select

from app.ai.embeddings import get_embedder
from app.ai.rag import index_event_policy
from app.db.models import Event
from app.db.session import SessionLocal, engine


async def main() -> None:
    embedder = get_embedder()
    start = time.perf_counter()
    async with SessionLocal() as db:
        events = list(await db.scalars(select(Event).order_by(Event.id)))
        for event in events:
            n = await index_event_policy(
                db, event_id=event.id, policy_text=event.policy_text, embedder=embedder
            )
            await db.commit()
            print(f"  event {event.id:>3} {event.title[:30]:30}  {n} chunks")
    await engine.dispose()
    print(f"done: {len(events)} events in {time.perf_counter() - start:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
