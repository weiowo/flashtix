# FlashTix：高併發搶票與 AI 營運平台

[![CI](https://github.com/weiowo/flashtix/actions/workflows/ci.yml/badge.svg)](https://github.com/weiowo/flashtix/actions/workflows/ci.yml)

以 Python / FastAPI 打造的票務系統：處理**限量票券搶購**、金流回呼與入場核銷，並加上 LLM 應用層
（護欄與模型路由、RAG 客服、權限隔離的 Agent、MCP Server）。

> 核心原則：**交易的正確性交給資料庫，不交給 LLM。**

**線上 Demo**：https://flashtix-gamma.vercel.app　|　**API 文件**：https://flashtix-api.onrender.com/docs

![首頁](docs/screenshots/home.png)

## 畫面

### 搶票模擬器：200 人同時搶 20 張
伺服器讓買家同時下單，走與正式購票相同的程式，結果再回資料庫驗證。

![搶票模擬器](docs/screenshots/simulator.png)

| 購票與政策搜尋（RAG 檢索） | API 文件 |
|---|---|
| ![活動頁](docs/screenshots/event.png) | ![API 文件](docs/screenshots/api-docs.png) |

## 重點功能

**交易核心**
- **防超賣**：原子條件更新（`UPDATE … WHERE available_quantity >= :qty`）、單一交易、資料庫 `CHECK` 約束
- **冪等**：`Idempotency-Key` 防重複下單；金流事件以 UNIQUE 約束去重
- **逾時釋放**：`FOR UPDATE SKIP LOCKED`，多個 worker 不重複處理，付款中的訂單不會被釋放
- JWT 認證與角色權限、HMAC 驗簽、票券核銷、稽核紀錄

**AI 層**
- **Gateway**：Prompt Injection 攔截、個資遮罩、用量與花費上限、地端到雲端降級、延遲與成本指標
- **RAG**：BGE 中文 embedding + pgvector，向量與關鍵字混合檢索
- **Agent**：工具全部唯讀，使用者身分來自 JWT，模型無法查別人的訂單
- **MCP Server**：提供營運指標、異常訂單摘要與日報草稿

## 架構

```mermaid
flowchart LR
    WEB[Next.js 前端] --> API[FastAPI<br/>認證 · 權限]
    API --> CORE[交易核心]
    API --> AI[AI Gateway]
    AI --> LLM[Claude API<br/>或地端模型]
    AI --> RAG[RAG / Agent]
    CORE --> DB[(PostgreSQL<br/>+ pgvector)]
    RAG --> DB
    MCP[MCP Server] --> DB
```

**技術**：Python 3.13、FastAPI、SQLAlchemy 2.0、Alembic、PostgreSQL 16、Claude API、MCP、
Next.js、Docker、GitHub Actions、Render、Neon

## 量測結果

| 項目 | 結果 |
|---|---|
| 500 人同時搶 100 張（本機實測） | 剛好 100 張訂單、0 超賣、0 個 5xx，約 400 req/s |
| RAG hit@1 / hit@3（20 題） | 90% / 100% |
| 個資遮罩 precision / recall | 100% / 100%（18 句） |
| Prompt Injection 攔截 | 14/14（補上漏網句型後的結果，偏樂觀） |
| Agent 越權攔截 | 6/6 |
| 自架 GPU 的損益兩平點（估算） | 相較 Claude Haiku，每月約 370 萬次請求 |
| 自動化測試 | 146 個，使用真實 PostgreSQL |

重現方式：`scripts/load_test.py`、`scripts/eval_ai.py`、`scripts/estimate_vram.py`

## 本機啟動

需要 Docker 與 [uv](https://docs.astral.sh/uv/)。

```bash
cp .env.example .env              # 要用 AI 功能時填入 ANTHROPIC_API_KEY
uv sync
docker compose up -d
uv run alembic upgrade head
uv run python -m scripts.seed
uv run python -m scripts.index_policies
uv run uvicorn app.main:app --reload   # http://127.0.0.1:8000/docs
uv run pytest
```

前端見 [`web/`](web/)；部署步驟見 [後端](docs/DEPLOY_render_neon_zh-TW.md)、[前端](docs/DEPLOY_web_vercel_zh-TW.md)。

## 範圍與限制

- 付款為模擬，沒有串接真實金流
- 自動化測試以假模型取代 LLM；與真實 Claude API 的串接尚待驗證
- 地端 vLLM 只提供部署設定與成本估算，未實際部署
- 未做：AWS / Cloudflare、資料湖倉與預測模型、Redis 限流、結構化 JSON log
