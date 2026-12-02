"""CORS：讓 Vercel 上的前端可以從瀏覽器呼叫這個 API。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


def add_cors(app: FastAPI, origins: list[str]) -> None:
    """只開放明確列出的來源（CORS_ORIGINS），沒設定就完全不開放跨來源。

    token 放在 Authorization header、不用 cookie，所以不需要 allow_credentials。
    """
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["Idempotent-Replayed", "X-Request-ID"],
        max_age=600,
    )
