"""簡單的記憶體內限流（sliding window），用於公開的高風險 POST API。

為什麼需要：前端的「一鍵試玩」會在瀏覽器自動產生訪客帳號並呼叫公開的註冊 API，
沒有任何限制的話，一支腳本就能灌爆 users 表。

為什麼放記憶體、不用 Redis：Render 免費方案只有單一實例，記憶體計數就夠用；
重啟會歸零也無所謂（這只是防濫用，不是計費）。多台機器時要改成 Redis（INCR + EXPIRE）。
"""

import logging
import time
from collections import deque
from collections.abc import Callable
from functools import lru_cache
from ipaddress import IPv6Address, IPv6Network, ip_address

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import TooManyRequestsError

logger = logging.getLogger(__name__)


class SlidingWindowLimiter:
    """每個 key 在 window_seconds 內最多 limit 次。"""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
        message: str = "註冊次數太多，請稍後再試",
    ) -> None:
        self.message = message
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> None:
        """記一次；超過上限就丟 TooManyRequestsError（不記入這次，避免被擋的請求延長封鎖）。"""
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            retry_after = int(hits[0] + self.window - now) + 1
            raise TooManyRequestsError(
                self.message,
                details={"retry_after_seconds": retry_after},
            )
        hits.append(now)
        self._prune(now)

    def _prune(self, now: float) -> None:
        # 偶爾清掉已經沒有紀錄的 IP，避免字典無限長大
        if len(self._hits) < 10_000:
            return
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
            del self._hits[key]


def client_ip(request: Request) -> str:
    """取得用戶端 IP，當作限流的 key。

    每一層代理都把「連進來的 IP」附加在 X-Forwarded-For 的最右邊，所以左邊的值是用戶端自己
    可以亂填的，只有右邊 trusted_proxy_count 個是可信任的代理寫的 → 從右邊數第 N 個。
    數量不足或格式不對時退回連線 IP：大家會共用額度，但至少無法偽造。
    """
    peer = request.client.host if request.client else "unknown"
    count = get_settings().trusted_proxy_count
    if count == 0:
        return _rate_limit_key(peer) or peer
    # header 可能重複出現多次，要全部接起來才能從最右邊數
    hops = [h.strip() for h in ",".join(request.headers.getlist("x-forwarded-for")).split(",")]
    key = _rate_limit_key(hops[-count]) if len(hops) >= count else None
    if key is None:
        logger.warning(
            "X-Forwarded-For does not match TRUSTED_PROXY_COUNT=%d (got %d entries); "
            "rate limiting by peer address",
            count,
            len([h for h in hops if h]),
        )
        return _rate_limit_key(peer) or peer
    return key


def _rate_limit_key(value: str) -> str | None:
    """IPv4 用完整位址；IPv6 用 /64（一個用戶通常拿到整個 /64，逐一換位址就能繞過限流）。"""
    try:
        ip = ip_address(value)
    except ValueError:
        return None
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(IPv6Network((int(ip), 64), strict=False))
    return str(ip)


@lru_cache
def get_register_limiter() -> SlidingWindowLimiter:
    """FastAPI 依賴：整個程序共用一個 limiter（測試可用 dependency_overrides 換掉）。"""
    return SlidingWindowLimiter(limit=get_settings().register_per_ip_per_hour, window_seconds=3600)


@lru_cache
def get_login_limiter() -> SlidingWindowLimiter:
    """只依 IP、不依帳號限流：依帳號鎖定的話，任何人都能故意猜錯密碼把別人鎖在外面。"""
    return SlidingWindowLimiter(
        limit=get_settings().login_per_ip_per_15_minutes,
        window_seconds=15 * 60,
        message="登入次數太多，請稍後再試",
    )
