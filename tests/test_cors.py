"""CORS：只允許 CORS_ORIGINS 列出的前端網址，不用萬用字元。"""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.cors import add_cors

DB = "postgresql+asyncpg://u:p@localhost/db"


def _app(origins: list[str]) -> FastAPI:
    app = FastAPI()

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"ok": "yes"}

    add_cors(app, origins)
    return app


async def _preflight(app: FastAPI, origin: str):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        return await c.options(
            "/ping",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,idempotency-key",
            },
        )


async def test_allowed_origin_passes_preflight() -> None:
    r = await _preflight(_app(["https://flashtix.vercel.app"]), "https://flashtix.vercel.app")
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "https://flashtix.vercel.app"
    assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()


async def test_unknown_origin_is_rejected() -> None:
    r = await _preflight(_app(["https://flashtix.vercel.app"]), "https://evil.example")
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers


async def test_no_origins_configured_means_no_cors() -> None:
    r = await _preflight(_app([]), "https://flashtix.vercel.app")
    assert "access-control-allow-origin" not in r.headers


def test_origins_are_parsed_from_comma_separated_env() -> None:
    s = Settings(
        database_url=DB,
        cors_origins=" https://a.vercel.app/ ,http://localhost:3000,, ",
        _env_file=None,
    )
    assert s.cors_origin_list == ["https://a.vercel.app", "http://localhost:3000"]


def test_wildcard_origin_refused_in_production() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            database_url=DB,
            app_env="production",
            jwt_secret="a" * 32,
            payment_webhook_secret="b" * 32,
            cors_origins="*",
            _env_file=None,
        )
