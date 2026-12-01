"""X-Request-ID：每個請求一個追蹤 ID，寫進回應 header 與 audit_logs，方便串起同一請求的所有紀錄。"""

import uuid
from contextvars import ContextVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# ContextVar：每個請求（每個 async task）各自獨立的「全域變數」
request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

HEADER = "x-request-id"


def get_request_id() -> str | None:
    return request_id_ctx.get()


class RequestIDMiddleware:
    """純 ASGI middleware（比 BaseHTTPMiddleware 輕量，也不會干擾 streaming）。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(HEADER.encode())
        request_id = incoming.decode()[:64] if incoming else uuid.uuid4().hex
        token = request_id_ctx.set(request_id)

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).append((HEADER.encode(), request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            request_id_ctx.reset(token)
