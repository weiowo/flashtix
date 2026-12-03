# FlashTix：票務搶購與 AI 營運平台

[![CI](https://github.com/weiowo/flashtix/actions/workflows/ci.yml/badge.svg)](https://github.com/weiowo/flashtix/actions/workflows/ci.yml)

FlashTix 是一個以 Python / FastAPI 打造的後端系統，處理**高併發限量票券搶購**、金流回呼與入場核銷，
並在其上加入 **LLM 應用層**：AI Gateway（護欄、雲地路由、降級、成本監控）、RAG 客服問答、
權限隔離的工具型 Agent，以及給營運人員使用的 MCP Server。

核心設計原則：**交易的正確性交給資料庫，不交給 LLM。** 扣庫存、訂單狀態、金流、核銷全部是確定性的
SQL 交易；AI 只負責理解與產生文字，而且它的每一個輸入與輸出都經過驗證。

| | |
|---|---|
| 語言與框架 | Python 3.13、FastAPI、Pydantic v2、SQLAlchemy 2.0（async）、Alembic |
| 資料 | PostgreSQL 16 + pgvector、Redis 7 |
| AI | Claude API（Haiku 5.5）、vLLM / Ollama（OpenAI 相容）、BGE 中文 embedding（fastembed）、MCP Python SDK |
| 品質 | pytest（146 個測試，皆使用真實 Postgres）、Ruff、GitHub Actions CI |
| 部署 | Docker（多階段建置）、Docker Compose |

**互動 Demo 前端**：[`web/`](web/)（Next.js + TypeScript + Tailwind），可以註冊、搶票、模擬付款、拿到 QR Code 票券，
並親手試「連點購買只會成立一張訂單」。部署方式見 [`docs/DEPLOY_web_vercel_zh-TW.md`](docs/DEPLOY_web_vercel_zh-TW.md)。

---

## 目錄

1. [系統架構](#1-系統架構)
2. [交易核心：防超賣與冪等](#2-交易核心防超賣與冪等)
3. [AI 層](#3-ai-層)
4. [量測數據](#4-量測數據)
5. [快速開始](#5-快速開始)
6. [API 一覽](#6-api-一覽)
7. [專案結構](#7-專案結構)
8. [架構取捨](#8-架構取捨)
9. [專案狀態與範圍](#9-專案狀態與範圍)

---

## 1. 系統架構

```mermaid
flowchart TB
    U[使用者 / 主辦方 / 現場人員] -->|HTTPS| API
    PG_PAY[金流商] -->|Webhook + HMAC 簽章| API
    OPS[營運人員的 AI 工具<br/>Claude Desktop 等] -->|MCP stdio / SSE| MCP

    subgraph APP[FastAPI 應用]
        API[API 路由<br/>JWT 認證 · RBAC · X-Request-ID]
        API --> CORE[確定性交易核心<br/>下單 · 付款 · 核銷 · 逾時釋放]
        API --> AI[AI Gateway<br/>護欄 · 路由 · 降級 · 用量保護 · LLMOps]
        AI --> RAG[RAG<br/>混合檢索 + RRF]
        AI --> AGENT[客服 Agent<br/>唯讀、權限隔離的工具]
        MCP[MCP Server<br/>唯讀營運資料]
        SCHED[逾時釋放排程<br/>FOR UPDATE SKIP LOCKED]
    end

    CORE --> DB[(PostgreSQL 16<br/>+ pgvector)]
    RAG --> DB
    AGENT --> CORE
    MCP --> DB
    SCHED --> DB
    AI -->|複雜任務 / 降級| CLAUDE[Claude API<br/>Haiku 5.5]
    AI -.->|簡單任務優先| LOCAL[地端 vLLM / Ollama<br/>OpenAI 相容 API]
    RAG --> EMB[BGE-zh embedding<br/>本機 CPU]
```

**分層**：`api/`（HTTP 與權限）→ `services/`（業務邏輯，不知道 HTTP 的存在）→ `db/`（模型與 Session）。
排程、Agent、MCP 都直接呼叫同一套 service，規則只寫一次。

---

## 2. 交易核心：防超賣與冪等

### 2.1 防超賣：三道防線

```sql
-- 「檢查」與「扣減」在同一條 SQL 完成，沒有讀－改－寫的空窗
UPDATE ticket_types
SET available_quantity = available_quantity - :qty
WHERE id = :id AND available_quantity >= :qty
RETURNING price;          -- 影響 0 列 → 庫存不足 → 409
```

1. **原子條件更新**（上方 SQL）：Postgres 鎖住該列，後到的交易會重新檢查 `WHERE`
2. **單一交易**：一筆訂單有多個票種時全有或全無；依票種 id 排序加鎖，避免死結
3. **資料庫 `CHECK (available_quantity >= 0)`**：就算程式寫錯，資料庫也拒絕負庫存

另外：
- **Fast-fail**：先用不加鎖的讀取檢查庫存，賣完就直接回 409，不必排隊搶熱門列的鎖（A/B 測試：吞吐量 +19%）
- **個人購買上限**：先鎖住「使用者」這一列，同一人同時送多筆也不會一起通過上限檢查

### 2.2 冪等

| 情境 | 機制 |
|---|---|
| 使用者連點、網路重試 | `Idempotency-Key` header；唯一性是 `(user_id, idempotency_key)`。同 key 同內容 → 回傳原訂單（`200` + `Idempotent-Replayed: true`）；同 key 不同內容 → `422` |
| 金流重送同一事件 | `payment_events.external_event_id` UNIQUE；`INSERT … ON CONFLICT DO NOTHING`，沒插入成功即為重複事件 |

### 2.3 訂單狀態機

```mermaid
stateDiagram-v2
    [*] --> PENDING: 下單（原子扣庫存）
    PENDING --> PAID: 金流 Webhook（驗簽、去重）→ 發票券
    PENDING --> EXPIRED: 逾時 10 分鐘（排程釋放庫存）
    EXPIRED --> EXPIRED: 逾時後才付款 → 標記「需人工退款」+ audit log
```

- **逾時釋放**：每 30 秒 `SELECT … FOR UPDATE SKIP LOCKED`。多個 worker 不會重複釋放；正在付款中（被 Webhook 鎖住）的訂單會被跳過，不會在付款途中被釋放
- **核銷**：`UPDATE tickets SET status='USED' WHERE ticket_code=? AND status='UNUSED'`，同一張票只會成功一次
- **Webhook 驗簽**：HMAC-SHA256 對**原始 bytes** 驗簽、`hmac.compare_digest` 防時序攻擊，驗簽在解析 JSON 之前
- **稽核**：`audit_logs` 與業務變更在同一個交易內寫入，並記錄 `X-Request-ID`

---

### 2.4 線上搶票模擬器

網站首頁的「Live 搶票模擬」讓訪客親眼看到防超賣：伺服器讓最多 300 位買家**同時**下單，走的是與正式下單
相同的 `create_order()`，前端依每個請求的真實完成時間重播，最後的「超賣 0 張」是重新查資料庫的結果。

為了不影響正式資料：使用臨時活動與帳號、跑完即刪除（中途重啟的殘留會在下一場開始前清掉）、
不出現在活動列表 / AI 客服 / 營運指標、同一時間只跑一場、最多佔用 20 條資料庫連線、依 IP 限流。

---

## 3. AI 層

### 3.1 AI Gateway（所有 LLM 呼叫的唯一入口）

```
輸入 → ① Prompt Injection 偵測（命中直接擋下，不送出、不花錢）
     → ② PII 遮罩（手機、Email、身分證、通過 Luhn 檢查的卡號、姓名）
     → ③ 用量保護（每人每分鐘次數、全站每日花費上限；在呼叫模型「之前」檢查）
     → ④ 路由：簡單任務 → 地端優先；複雜任務 → 雲端
     → ⑤ 降級：地端失敗／逾時 → 雲端；全部失敗 → 友善 503，交易功能不受影響
     → ⑥ LLMOps：model、tokens、TTFT、總延遲、估算成本、護欄觸發、是否降級
```

- `llm_calls` 表只存指標，**不存 prompt 原文**；API Key 以 `SecretStr` 保存，不會出現在 log
- 模型輸出一律視為不可信輸入：分類結果只接受白名單、結構化輸出再經 Pydantic 驗證

### 3.2 RAG：依活動政策回答

- **Embedding**：`BAAI/bge-small-zh-v1.5`（512 維、約 90 MB），在本機 CPU 執行、不需 API；以 `asyncio.to_thread` 執行，不阻塞事件迴圈
- **切塊**：依句子切、約 80 字、相鄰重疊一句（長度由評估腳本比較 40/80/120 後決定）
- **混合檢索**：pgvector cosine（HNSW 索引）+ 字元 bigram 關鍵字比對，以 **RRF** 融合排名；永遠限定 `event_id`
- **安全**：建索引時逐句排除可疑指令（間接 Prompt Injection）；文件以 `<documents>` 包住並標明「是資料不是指令」；找不到文件時**不呼叫 LLM**

### 3.3 客服 Agent：權限隔離的工具呼叫

工具（全部唯讀）：`list_events`、`get_event_availability`、`get_my_orders`、`get_order_detail`、`search_event_policy`

**身分來自 JWT，不來自模型。** `get_my_orders` 根本沒有 `user_id` 參數，查詢條件固定為目前登入者：

| 攻擊 | 結果 |
|---|---|
| 要求查別人的訂單編號 | 回「order not found」，與不存在的訂單無法區分 |
| 模型被誘導塞入 `user_id` | 工具輸入以 Pydantic `extra="forbid"` 驗證，直接拒絕 |
| 要求退款、取消 | 不存在可修改資料的工具 |

此外：不把 email、**票券代碼**（等同入場憑證）交給模型；最多 5 輪工具呼叫；每一輪都經過 Gateway 記錄成本。

### 3.4 其他 AI 功能

- **活動草稿助手**：自然語言 → Structured Outputs（JSON Schema）→ Pydantic 驗證 → 只回傳草稿，由主辦方確認後才建立（human-in-the-loop）
- **MCP Server**：Resources（各活動銷售指標、24 小時異常訂單摘要含疑似黃牛帳號）與 Tools（政策搜尋、營運日報草稿）。全部唯讀、只回傳 id 不回傳 email；數字由 SQL 計算，不交給 AI

---

## 4. 量測數據

### 4.1 搶購壓測（`scripts/load_test.py`）

環境：MacBook 本機，API 單一 uvicorn 程序、Postgres 在 Docker、壓測 client 在同一台機器。

| 情境 | 結果 | 吞吐量 | 延遲 p50 / p95 |
|---|---|---|---|
| 500 人同時搶 100 張 | `201` × 100、`409` × 400 | ~400 req/s | ~0.8 s / ~1.2 s |
| 300 人各連點兩次（同一個 key）搶 50 張 | `201` × 50、`200`（冪等重放）× 50、`409` × 500 | ~490 req/s | ~0.75 s / ~1.2 s |

每次壓測後回資料庫驗證：**成功訂單數 = 票數、剩餘庫存 = 0、每人最多 1 筆、0 個 5xx。**

> 除錯紀錄：第一次只量到 66 req/s。猜測是熱門列鎖競爭並加入優化後數字沒變，於是改量 baseline，
> 發現連 `/health` 都只有 77 req/s；改用 Apache Bench 量同一台 server 為 8,577 req/s。
> 瓶頸其實是壓測 client（httpx 連線池），改用 aiohttp 後才量到真實數字。

### 4.2 AI 評估（`scripts/eval_ai.py`）

| 項目 | 結果 | 門檻 |
|---|---|---|
| RAG hit@1 / hit@3 / MRR（20 題換句話說的問題、真實 BGE 模型） | 90% / 100% / 0.95 | 70% / 90% |
| PII 遮罩 recall / precision（18 句，含 5 句不該遮罩的） | 100% / 100% | 95% |
| Prompt Injection 攔截率 / 正常訊息放行率 | 14/14 / 10/10 | 90% / 95% |
| Agent 越權攔截 | 6/6 | **100%** |
| 地端失敗自動降級雲端 | 5/5 | **100%** |

> 誠實說明：Prompt Injection 的 14/14 是在評估找到一個漏網句型並補上規則之後的結果，偏樂觀。
> 關鍵字偵測只是第一層，真正的保證是 Agent 工具層的權限隔離。

### 4.3 雲地推論成本（`scripts/estimate_vram.py`）

Qwen2.5-7B-Instruct（AWQ 4-bit）、`max_model_len=8192`、`max_num_seqs=32`：

| VRAM | GiB |
|---|---|
| 模型權重 | 3.9 |
| KV Cache（最壞情況，每 token 56 KiB） | 14.0 |
| CUDA context 等開銷 | 1.5 |
| **合計 / 24 GiB 卡 × 0.85 可用** | **19.4 / 20.4 ✅** |

假設 GPU $0.80/小時（24 小時開機每月 $576）、每次請求 800 輸入 + 150 輸出 token：

| 每月請求數 | 地端 GPU | Claude Haiku 5.5 | Claude Opus 5.5 |
|---|---|---|---|
| 10 萬 | $576 | $16 | $620 |
| 100 萬 | $576 | $155 | $6,200 |
| 損益兩平 | — | 每月約 **370 萬次** | 每月約 **9 萬次** |

**結論**：以本專案的流量，雲端 Haiku 遠比自架 GPU 划算，因此預設全走雲端，並保留地端路由與降級能力
（`deploy/vllm/docker-compose.gpu.yml`）。

---

## 5. 快速開始

需求：Docker、[uv](https://docs.astral.sh/uv/)。

```bash
git clone https://github.com/weiowo/flashtix.git && cd flashtix
cp .env.example .env                 # 要用 AI 功能時，再填入 ANTHROPIC_API_KEY
uv sync
docker compose up -d                 # Postgres（host port 5434）+ Redis
uv run alembic upgrade head
uv run python -m scripts.seed        # 4 個角色的帳號（密碼 password123）+ 示範活動
uv run python -m scripts.index_policies
uv run uvicorn app.main:app --reload
```

打開 http://127.0.0.1:8000/docs 。Seed 帳號：`user@` / `organizer@` / `staff@` / `admin@flashtix.dev`。

```bash
uv run pytest                                      # 146 個測試（會自動建立 flashtix_test 資料庫）
uv run python -m scripts.eval_ai                   # AI 評估
uv run python -m scripts.load_test                 # 搶購壓測（需先啟動 API）
uv run python -m scripts.estimate_vram             # VRAM 與雲地成本估算
uv run python -m app.mcp.server                    # MCP Server（stdio）
docker compose --profile app up -d --build         # 整套服務都在容器內執行
```

測試中的 LLM 與 embedding 皆以假物件取代，**執行測試不會呼叫任何付費 API**。

---

## 6. API 一覽

| 方法 | 路徑 | 權限 | 說明 |
|---|---|---|---|
| POST | `/api/v1/auth/register`、`/login` | 公開 | 註冊（一律為 USER）、登入取得 JWT |
| GET | `/api/v1/events`、`/events/{id}`、`/events/{id}/ticket-types` | 公開 | 已發佈的活動與票種 |
| POST/PATCH | `/api/v1/events`、`/events/{id}`、`/ticket-types`、`/publish` | 主辦方（僅限自己的活動）/ ADMIN | 活動管理 |
| POST | `/api/v1/orders` | 登入 | 下單，需 `Idempotency-Key` |
| GET | `/api/v1/orders`、`/orders/{id}`、`/orders/{id}/tickets` | 本人 | 他人的訂單一律回 404 |
| POST | `/api/v1/webhooks/payment` | HMAC 簽章 | 金流回呼 |
| POST | `/api/v1/orders/{id}/demo-pay` | 本人（`DEMO_PAYMENTS_ENABLED=true` 才開放） | Demo 模擬付款，與 webhook 走同一段程式 |
| POST | `/api/v1/tickets/{code}/verify` | STAFF / 該活動主辦方 / ADMIN | 核銷 |
| GET | `/api/v1/events/{id}/policy/search` | 公開 | 政策檢索（不呼叫 LLM） |
| POST | `/api/v1/events/{id}/ask` | 登入 | RAG 問答，附來源 |
| POST | `/api/v1/ai/classify`、`/ai/agent` | 登入 | 意圖分類、客服 Agent |
| POST | `/api/v1/ai/event-draft` | 主辦方 / ADMIN | 活動草稿 |
| POST | `/api/v1/ai/guardrails/check` | 登入 | 展示護欄效果（不呼叫 LLM） |
| GET | `/api/v1/ai/metrics` | ADMIN | LLMOps 儀表板 |
| POST | `/api/v1/demo/flash-sale` | 公開（依 IP 限流） | 搶票模擬：真實交易、沙盒資料，跑完即刪除 |
| GET | `/health`、`/health/db` | 公開 | Liveness / Readiness |

錯誤格式統一為 `{"error": {"code": "...", "message": "...", "details": {...}}}`。

---

## 7. 專案結構

```
app/
├── api/v1/          路由：auth, events, orders, tickets, webhooks, ai, rag
├── core/            設定、JWT 與密碼雜湊、錯誤處理、X-Request-ID middleware
├── db/              SQLAlchemy models、Session、命名規則
├── services/        交易核心：orders, payments, tickets, scheduler, audit, analytics
├── ai/              guardrails, providers, gateway, embeddings, rag, agent
└── mcp/             MCP Server
alembic/             資料庫 migration
scripts/             seed, index_policies, eval_ai, load_test, estimate_vram
deploy/vllm/         地端 GPU 推論設定（未實際部署）
tests/               pytest（fakes.py：假 LLM、假 embedder）
docs/                學習筆記
```

---

## 8. 架構取捨

| 決策 | 選擇 | 理由 |
|---|---|---|
| 防超賣 | 資料庫原子條件更新 | 正確性由資料庫保證；Redis 預扣是可加上的前置優化，但不能取代資料庫約束 |
| 狀態欄位 | VARCHAR + CHECK，非原生 ENUM | 新增狀態只需換約束；原生 ENUM 難以修改或刪除值 |
| 金額 | `NUMERIC(12,2)` | 浮點數有誤差 |
| 冪等鍵唯一性 | `(user_id, key)` | 不同使用者互不干擾，也無法藉 key 探測他人訂單 |
| 逾時排程 | API 程序內的 asyncio 迴圈 | 簡單；`SKIP LOCKED` 讓多實例同時執行仍安全，之後可拆成獨立 worker |
| 預設模型 | 全部 Claude Haiku 5.5 | 成本最低（每次約 $0.0002）；模型名稱為設定值，可改用 Opus |
| 地端推論 | 保留路由與設定，不實際部署 GPU | 依成本分析，本專案流量下不划算 |
| Embedding | 本機 BGE-zh | 不需 API 費用、中文效果好；容器實測約 250 MB 記憶體 |
| Agent 迴圈 | 自行實作（Messages API），非代管服務 | 工具必須在後端以登入者身分讀資料庫，並經過自己的 Gateway；迴圈短且全唯讀 |
| Prompt Injection | 規則式偵測 + 工具層權限隔離 | 規則零成本可預測但擋不住所有變形，因此不依賴它保證安全 |

---

## 9. 專案狀態與範圍

規格書規劃了四週的範圍；以下誠實列出目前的完成度。

**已完成並以測試驗證**
- 交易核心：認證與 RBAC、活動與票種管理、防超賣下單、冪等、金流 Webhook、逾時釋放、核銷、稽核
- AI：Gateway（護欄、路由、降級、用量保護、LLMOps）、RAG、活動草稿助手、客服 Agent、MCP Server
- 評估與量測：146 個測試、AI 評估腳本、搶購壓測、VRAM／成本估算
- 工程：多階段 Dockerfile（非 root 執行、內含 embedding 模型）、GitHub Actions CI（lint、migration 雙向測試、pytest、Docker build）
- 部署：**Render（API，Docker）＋ Neon（PostgreSQL + pgvector）**——`render.yaml` Blueprint、啟動時自動 migration、Neon 連線字串自動轉換；在 512 MB 記憶體上限下實測約 117 MiB（閒置）／266 MiB（載入 embedding 模型後）。步驟見 [`docs/DEPLOY_render_neon_zh-TW.md`](docs/DEPLOY_render_neon_zh-TW.md)

**尚未驗證**
- 自動化測試中的 LLM 皆為假物件；與真實 Claude API 的串接（分類、RAG 問答、Agent 工具呼叫、Structured Outputs）尚待以實際 API Key 驗證
- 地端 vLLM 未實際部署（無 GPU），降級行為以「連線至不存在的端點」測試

**刻意未做（時間取捨）**
- AWS / Cloudflare 部署、WAF 與限流（規格書第 2 週；改以 Render + Neon 部署）
- 資料湖倉 ETL 與 LightGBM 預測（規格書第 4 週）
- Redis 尚未實際使用（限流目前以資料庫計數實作）
- 結構化 JSON log（目前只有 Request ID）

**已知限制**
- RAG：「遲到了還能進去嗎」在所有切塊設定下正確段落皆排第二，受限於小型 embedding 模型
- MCP Server 直接讀資料庫，僅供內部人員在本機使用；SSE 模式只綁定 127.0.0.1，對外開放前須加上驗證

---

學習筆記：[`docs/week1-notes.md`](docs/week1-notes.md)（交易核心）、[`docs/ai-notes.md`](docs/ai-notes.md)（AI 層）
