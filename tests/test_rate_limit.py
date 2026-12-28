"""註冊與登入的每 IP 限流，以及用戶端 IP 的判斷（不能被偽造的 X-Forwarded-For 騙過）。"""

from collections.abc import Callable

import pytest
from fastapi import Request
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError
from app.core.rate_limit import SlidingWindowLimiter, client_ip

PEER = "192.0.2.1"


@pytest.fixture
def trusted_proxies(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    return lambda n: monkeypatch.setattr(get_settings(), "trusted_proxy_count", n)


def _body(i: int) -> dict[str, str]:
    return {"email": f"guest-{i}@demo.flashtix.dev", "password": "s3cret-pass-123"}


async def test_register_is_limited_per_ip(
    client: AsyncClient, register_limiter, trusted_proxies
) -> None:
    trusted_proxies(2)
    register_limiter.limit = 2
    ip_a = {"X-Forwarded-For": "203.0.113.7, 10.0.0.1"}  # 右邊數第 2 個是用戶端
    ip_b = {"X-Forwarded-For": "198.51.100.9, 10.0.0.1"}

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


async def test_login_is_limited_per_ip(client: AsyncClient, login_limiter, trusted_proxies) -> None:
    trusted_proxies(1)
    login_limiter.limit = 2
    assert (await client.post("/api/v1/auth/register", json=_body(0))).status_code == 201
    ip_a = {"X-Forwarded-For": "203.0.113.7"}
    wrong = {**_body(0), "password": "nope-nope"}

    for _ in range(2):
        r = await client.post("/api/v1/auth/login", json=wrong, headers=ip_a)
        assert r.status_code == 401

    # 額度用完後，密碼正確也不行（否則攻擊者看得出猜對了）
    r = await client.post("/api/v1/auth/login", json=_body(0), headers=ip_a)
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_requests"
    # 換一個偽造的最左邊 IP 也繞不過去
    spoofed = {"X-Forwarded-For": "1.2.3.4, 203.0.113.7"}
    r = await client.post("/api/v1/auth/login", json=_body(0), headers=spoofed)
    assert r.status_code == 429

    # 別的 IP 仍然可以登入同一個帳號
    ip_b = {"X-Forwarded-For": "198.51.100.9"}
    r = await client.post("/api/v1/auth/login", json=_body(0), headers=ip_b)
    assert r.status_code == 200


@pytest.mark.parametrize(
    ("count", "forwarded", "expected"),
    [
        (0, ["203.0.113.7"], PEER),  # 沒有代理：完全不看 header
        (1, ["1.2.3.4, 203.0.113.7"], "203.0.113.7"),
        (3, ["1.2.3.4, 203.0.113.7, 172.70.0.1, 10.0.0.1"], "203.0.113.7"),  # Render
        (2, ["1.2.3.4", "203.0.113.7, 10.0.0.1"], "203.0.113.7"),  # 重複的 header 要接起來
        (3, ["203.0.113.7, 10.0.0.1"], PEER),  # 數量不足
        (1, ["not-an-ip"], PEER),
        (1, [], PEER),
        (1, ["2001:db8:1:2:aaaa::1"], "2001:db8:1:2::/64"),  # IPv6 以 /64 計
        (1, ["::ffff:203.0.113.7"], "203.0.113.7"),
    ],
)
def test_client_ip(trusted_proxies, count: int, forwarded: list[str], expected: str) -> None:
    trusted_proxies(count)
    headers = [(b"x-forwarded-for", v.encode()) for v in forwarded]
    request = Request({"type": "http", "headers": headers, "client": (PEER, 1234)})
    assert client_ip(request) == expected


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
