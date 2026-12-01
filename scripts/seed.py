"""建立本機開發用的測試資料。可重複執行：已存在的資料會略過。

用法：uv run python -m scripts.seed
"""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import Event, EventStatus, TicketType, User, UserRole
from app.db.session import SessionLocal, engine

DEV_PASSWORD = "password123"  # 只用於本機開發
SEED_USERS = [
    ("user@flashtix.dev", UserRole.USER),
    ("organizer@flashtix.dev", UserRole.ORGANIZER),
    ("staff@flashtix.dev", UserRole.STAFF),
    ("admin@flashtix.dev", UserRole.ADMIN),
]
SEED_EVENT_TITLE = "FlashTix Demo Concert"


async def seed() -> None:
    async with SessionLocal() as db:
        users: dict[UserRole, User] = {}
        for email, role in SEED_USERS:
            user = await db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, password_hash=hash_password(DEV_PASSWORD), role=role)
                db.add(user)
                print(f"+ user {email} ({role.value})")
            users[role] = user
        await db.flush()

        event = await db.scalar(select(Event).where(Event.title == SEED_EVENT_TITLE))
        if event is None:
            now = datetime.now(UTC)
            event = Event(
                organizer_id=users[UserRole.ORGANIZER].id,
                title=SEED_EVENT_TITLE,
                description="本機開發用的示範活動",
                policy_text=(
                    "退票政策：活動開始 7 天前可全額退票，之後不予退票。\n"
                    "入場規定：請攜帶 QR Code 票券，每張票限一人入場。"
                ),
                status=EventStatus.PUBLISHED,
                starts_at=now + timedelta(days=30),
                ends_at=now + timedelta(days=30, hours=3),
            )
            db.add(event)
            await db.flush()
            for name, price, qty, max_per_user in [
                ("VIP", Decimal("3800"), 10, 2),
                ("General", Decimal("1800"), 100, 4),
            ]:
                db.add(
                    TicketType(
                        event_id=event.id,
                        name=name,
                        price=price,
                        total_quantity=qty,
                        available_quantity=qty,
                        max_per_user=max_per_user,
                        sale_starts_at=now - timedelta(minutes=1),
                        sale_ends_at=now + timedelta(days=29),
                    )
                )
            print(f"+ event '{SEED_EVENT_TITLE}' with ticket types VIP x10, General x100")

        await db.commit()
    await engine.dispose()
    print(f"done. all seed users use password: {DEV_PASSWORD}")


if __name__ == "__main__":
    asyncio.run(seed())
