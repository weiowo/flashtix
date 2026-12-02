"""部署相關設定：雲端資料庫連線字串轉換、正式環境金鑰檢查、關閉 RAG 時的降級行為。"""

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.ai.embeddings import DisabledEmbedder, get_embedder
from app.core.config import Settings, normalize_database_url
from app.db.models import UserRole
from app.main import app
from tests.test_rag import _published_event

NEON = (
    "postgresql://alex:AbC123dEf@ep-cool-darkness-123456.ap-southeast-1.aws.neon.tech/neondb"
    "?sslmode=require&channel_binding=require"
)


def test_neon_url_is_converted_for_asyncpg() -> None:
    assert normalize_database_url(NEON) == (
        "postgresql+asyncpg://alex:AbC123dEf@ep-cool-darkness-123456.ap-southeast-1.aws.neon.tech"
        "/neondb?ssl=require"
    )


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://flashtix:flashtix@localhost:5434/flashtix",
        "postgresql+asyncpg://u:p@host/db?ssl=require",
    ],
)
def test_asyncpg_urls_are_left_alone(url: str) -> None:
    assert normalize_database_url(url) == url


def test_settings_normalize_database_url() -> None:
    settings = Settings(database_url=NEON, _env_file=None)
    assert str(settings.database_url).startswith("postgresql+asyncpg://")
    assert "sslmode" not in str(settings.database_url)


def test_production_refuses_default_secrets() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(database_url=NEON, app_env="production", _env_file=None)
    ok = Settings(
        database_url=NEON,
        app_env="production",
        jwt_secret="a" * 32,
        payment_webhook_secret="b" * 32,
        _env_file=None,
    )
    assert ok.redis_url is None  # Redis 選填：部署時不設定也能啟動


async def test_rag_returns_503_when_embeddings_disabled(client: AsyncClient, make_user) -> None:
    app.dependency_overrides[get_embedder] = DisabledEmbedder
    event_id = await _published_event(client, make_user)  # 建立活動不受影響
    user = await make_user(UserRole.USER)

    r = await client.get(f"/api/v1/events/{event_id}/policy/search", params={"q": "退票"})
    assert r.status_code == 503
    r = await client.post(
        f"/api/v1/events/{event_id}/ask", json={"question": "可以退票嗎"}, headers=user.headers
    )
    assert r.status_code == 503
