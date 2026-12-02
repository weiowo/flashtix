# syntax=docker/dockerfile:1

# ---------- Stage 1: builder —— 安裝依賴（需要 uv、會產生快取，這些都不進最終 image） ----------
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

# 預先編譯 .pyc 加快啟動；從快取「複製」而非連結；禁止 uv 自己下載 Python（用 base image 的）
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# 先只複製依賴清單：程式碼改了但依賴沒變時，這一層可以直接用快取，build 快很多
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project


# ---------- Stage 2: runtime —— 只放執行需要的東西 ----------
FROM python:3.13-slim AS runtime

# 不用 root 執行：就算服務被攻破，攻擊者拿到的權限也有限
RUN useradd --create-home --uid 1000 app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    EMBEDDING_CACHE_DIR=/app/models

# RAG 用的 embedding 模型（約 90 MB）在 build 時就下載進 image：
# 容器啟動或冷啟動時不必再上網下載，也不怕 Hugging Face 暫時連不上
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-zh-v1.5', cache_dir='/app/models')" \
    && chown -R app:app /app/models

USER app
EXPOSE 8000

# PORT 可由平台注入（Render 會設定），沒有時用 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'))"

# 先跑 migration 再啟動 API（Render 免費方案沒有 pre-deploy command，見 scripts/start.sh）
CMD ["sh", "scripts/start.sh"]
