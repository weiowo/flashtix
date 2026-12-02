"""建立本機開發用的測試資料。可重複執行：已存在的資料會略過。

用法：uv run python -m scripts.seed
部署到公開網路時務必換掉預設密碼（見 docs/DEPLOY_render_neon_zh-TW.md）：
  SEED_PASSWORD='<自訂密碼>' DATABASE_URL='<Neon 連線字串>' uv run python -m scripts.seed
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.security import hash_password
from app.db.models import Event, EventStatus, TicketType, User, UserRole
from app.db.session import SessionLocal, engine

# 本機開發用預設密碼；部署到公開網路時用 SEED_PASSWORD 換掉，否則任何人都能登入 admin
DEV_PASSWORD = os.environ.get("SEED_PASSWORD", "password123")
SEED_USERS = [
    ("user@flashtix.dev", UserRole.USER),
    ("organizer@flashtix.dev", UserRole.ORGANIZER),
    ("staff@flashtix.dev", UserRole.STAFF),
    ("admin@flashtix.dev", UserRole.ADMIN),
]
SEED_EVENT_TITLE = "FlashTix Demo Concert"
# RAG 展示用的活動政策：內容夠多元，才看得出檢索有沒有找對段落
DEMO_POLICY = """退票政策：活動開始 7 天前（含）可申請全額退票，需酌收 10% 手續費。
活動開始前 7 天內恕不受理退票，但可透過平台轉讓給他人。
退款將於 14 個工作天內退回原付款方式。
入場規定：請出示 QR Code 電子票券，每張票限一人入場，票券截圖無效。
開放入場時間為演出前 90 分鐘，演出開始後 30 分鐘停止入場。
未滿 7 歲兒童謝絕入場，7 至 12 歲須由成人陪同。
場館規定：禁止攜帶外食、寵物、自拍棒與專業攝影器材。
可攜帶未開封的瓶裝水，場內不提供寄物服務。
若因天災等不可抗力因素取消演出，將全額退款，不收手續費。
發票將於活動結束後 7 天內以電子發票寄送至註冊信箱。"""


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
        if event is not None and event.policy_text != DEMO_POLICY:
            event.policy_text = DEMO_POLICY  # 舊的 seed 活動也更新成新版政策
            print("~ updated demo event policy (run scripts.index_policies to re-index)")
        if event is None:
            now = datetime.now(UTC)
            event = Event(
                organizer_id=users[UserRole.ORGANIZER].id,
                title=SEED_EVENT_TITLE,
                description="本機開發用的示範活動",
                policy_text=DEMO_POLICY,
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
    shown = DEV_PASSWORD if "SEED_PASSWORD" not in os.environ else "(the SEED_PASSWORD you set)"
    print(f"done. all seed users use password: {shown}")


if __name__ == "__main__":
    asyncio.run(seed())
