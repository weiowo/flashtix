"""POST /auth/register 的每 IP 限流（防止「一鍵試玩」的公開註冊被腳本濫用）。"""

import pytest
from httpx import AsyncClient

from app.core.errors import TooManyRequestsError
from app.core.rate_limit import SlidingWindowLimiter


def _body(i: int) -> dict[str, str]:
    return {"email": f"guest-{i}@demo.flashtix.dev", "password": "s3cret-pass-123"}


async def test_register_is_limited_per_ip(client: AsyncClient, register_limiter) -> None:
    register_limiter.limit = 2
    ip_a = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}  # 第一個才是用戶端，後面是代理
    ip_b = {"X-Forwarded-For": "198.51.100.9"}

    for i in range(2):
        r = await client.post("/api/v1/auth/register", json=_body(i), headers=ip_a)
        assert r.status_code == 201

    r = await client.post("/api/v1/auth/register", json=_body(2), headers=ip_a)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_requests"
    assert r.json()["error"]["details"]["retry_after_seconds"] > 0

    # 別的 IP 不受影響
    r = await client.post("/api/v1/auth/register", json=_body(3), headers=ip_b)
    assert r.status_code == 201


async def test_login_is_not_limited(client: AsyncClient, register_limiter) -> None:
    register_limiter.limit = 1
    assert (await client.post("/api/v1/auth/register", json=_body(0))).status_code == 201
    for _ in range(3):
        r = await client.post("/api/v1/auth/login", json=_body(0))
        assert r.status_code == 200


def test_window_slides() -> None:
    now = [0.0]
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=lambda: now[0])
    limiter.hit("ip")
    now[0] = 30
    limiter.hit("ip")
    with pytest.raises(TooManyRequestsError):
        limiter.hit("ip")
    now[0] = 61  # 第一次已經滑出視窗
    limiter.hit("ip")
    with pytest.raises(TooManyRequestsError):
        limiter.hit("ip")
    limiter.hit("other-ip")  # 不同 key 各自計算
