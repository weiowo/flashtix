# FlashTix 企業級票務搶購與智慧營運平台 — 技術規格書 (SPEC)

> **給 AI 開發助手（Claude Code）的執行指引：**
> 本專案採用「核心交易確定性（Deterministic Core）」與「AI 智慧與資料平台（AI & Data Platform）」分離的架構。
> 在實作任何功能前，請嚴格遵守第 2 節的工程與資安約束，並依照第 5 節的四週里程碑循序推進。每次修改資料庫結構必須產生 Alembic Migration；所有關鍵業務邏輯必須附帶 `pytest` 整合測試。

---

## 1. 系統願景與整體架構

**FlashTix** 是一個支援高併發限量票券搶購、即時核銷，並結合雲地混合 LLM 推論、RAG/Agent 客服營運與資料湖倉預測模型的全端/後端系統。

```text
[ 使用者 / 主辦方 / 營運人員 ]
           │
           ▼ (HTTPS / WAF / Rate Limiting / CDN)
    [ Cloudflare ]
           │
           ├──► [ 靜態資源 / 活動海報 ] ──► [ AWS S3 ]
           │
           └──► [ API Gateway / Reverse Proxy ] ──► [ AWS EC2 (Docker Compose) ]
                                                           │
        ┌──────────────────────────────────────────────────┼──────────────────────────────────────────────────┐
        ▼                                                  ▼                                                  ▼
[ 1. 確定性交易核心 ]                             [ 2. AI 推論與 Agent 層 ]                         [ 3. 資料湖倉與 ML 層 ]
- FastAPI + SQLAlchemy 2.x                       - Guardrails (PII遮罩 / Injection防禦)             - ETL 管線 (增量抽取交易資料)
- PostgreSQL (AWS RDS)                           - 雲地模型路由 (Cloud API / 地端 vLLM 量化)         - Lakehouse (DuckDB + Parquet 分層)
- Redis (限流 / 快取 / 排程鎖)                     - RAG (pgvector) + Tool Use + MCP Server          - 表格型 ML (完售需求預測 / 異常偵測)
- 搶購防超賣 / Webhook / 逾時釋放 / 核銷            - LLMOps 監控 (TTFT / Token / 成本 / 評估)          - 模型推論端點與排程回寫
```

---

## 2. 核心工程與資安約束（Mandatory Guardrails）

1. **交易絕對確定性**：庫存扣減、訂單狀態流轉、金流回呼、票券核銷**嚴禁**交由 LLM 決定。必須透過資料庫 Transaction 與條件式更新（Conditional Update）保證 ACID 與防超賣。
2. **冪等性（Idempotency）**：
   * 建立訂單端點必須支援 `Idempotency-Key` Header，防止網路重試或連點造成重複建單。
   * 金流 Webhook 必須依據外部 `event_id` 進行資料庫層級去重。
3. **AI 資安與資料治理**：
   * 所有進入 LLM 的 Prompt 必須先經過 PII（個資：手機、信箱、身分證、完整姓名）遮罩處理，日誌系統（Logs）嚴禁記錄明文個資或 API Key。
   * Agent 呼叫內部 Tool 或 MCP 時，必須繼承當前使用者的 RBAC 權限上下文（不可越權查詢他人訂單）。
4. **可觀測性與降級機制**：
   * 所有 API 請求需綁定 `X-Request-ID` 並輸出結構化 JSON Log。
   * 地端 vLLM 不可用或超時時，路由層必須能自動降級（Fallback）至雲端備援模型或友善錯誤提示，不得導致主服務崩潰。

---

## 3. 技術棧選型 (Tech Stack)

* **語言與框架**：Python 3.11+、FastAPI、Pydantic v2、Uvicorn
* **資料儲存與 ORM**：PostgreSQL 16（含 `pgvector` 擴充）、SQLAlchemy 2.0 (Async)、Alembic、Redis 7
* **背景任務與排程**：APScheduler 或 Celery / arq（處理逾時訂單釋放與增量 ETL）
* **AI 與推論**：
  * 推論引擎：vLLM（支援 AWQ / FP8 量化模型部署與 OpenAI 相容介面）
  * 編排與整合：Official LLM SDKs、MCP (Model Context Protocol) Python SDK、BGE / OpenAI Embedding
* **資料工程與 ML**：DuckDB、PyArrow (Parquet)、Pandas / Polars、LightGBM / Scikit-learn
* **測試與品質**：`pytest`、`pytest-asyncio`、`httpx`、Ruff (Linter/Formatter)
* **基礎設施與 CI/CD**：Docker、Docker Compose、AWS (EC2, RDS, S3)、Cloudflare (DNS, SSL, WAF, Rate Limit)、GitHub Actions

---

## 4. 核心模組規格詳解

### 4.1 模組 A：確定性交易核心 (Transactional Core)

#### 資料表設計 (PostgreSQL)
* `users`: `id`, `email` (Unique), `password_hash`, `role` (`USER` | `ORGANIZER` | `STAFF` | `ADMIN`), `created_at`
* `events`: `id`, `organizer_id`, `title`, `description`, `policy_text`, `status` (`DRAFT` | `PUBLISHED` | `ENDED`), `starts_at`, `ends_at`
* `ticket_types`: `id`, `event_id`, `name`, `price`, `total_quantity`, `available_quantity` (Constraint: `>= 0`), `max_per_user`, `sale_starts_at`, `sale_ends_at`
* `orders`: `id`, `user_id`, `event_id`, `idempotency_key` (Unique), `total_amount`, `status` (`PENDING` | `PAID` | `EXPIRED` | `CANCELLED` | `REFUNDED`), `expires_at`, `created_at`
* `order_items`: `id`, `order_id`, `ticket_type_id`, `quantity`, `unit_price`
* `tickets`: `id`, `ticket_code` (Unique), `order_id`, `ticket_type_id`, `user_id`, `status` (`UNUSED` | `USED` | `VOID`), `used_at`, `verified_by`
* `payment_events`: `id`, `external_event_id` (Unique), `order_id`, `payload_hash`, `status`, `processed_at`
* `audit_logs`: `id`, `actor_id`, `action`, `target_type`, `target_id`, `diff_json`, `request_id`, `created_at`

#### 關鍵業務邏輯
1. **防超賣搶購 (`POST /api/v1/orders`)**：
   * 驗證活動狀態、開賣時間與使用者累計購買上限。
   * 在單一 DB Transaction 內執行原子更新：`UPDATE ticket_types SET available_quantity = available_quantity - :qty WHERE id = :id AND available_quantity >= :qty`。若影響列數為 0，立即回滾並回傳 `409 Conflict`（庫存不足）。
   * 設定 `expires_at = now() + 10 minutes`。
2. **金流 Webhook (`POST /api/v1/webhooks/payment`)**：
   * 驗證 HMAC 簽章。寫入 `payment_events`（利用 Unique 約束擋掉重複事件）。
   * 僅當訂單狀態為 `PENDING` 時轉為 `PAID`，並批次生成對應數量的 `tickets`。若訂單已為 `EXPIRED`，標記為需人工退款異常並寫入 `audit_logs`。
3. **逾時釋放排程**：
   * 每 30 秒掃描 `status = 'PENDING' AND expires_at < now()` 之訂單（使用 `SELECT ... FOR UPDATE SKIP LOCKED` 避免多 Worker 重複處理），將訂單轉為 `EXPIRED` 並原子加回 `available_quantity`。
4. **票券核銷 (`POST /api/v1/tickets/{ticket_code}/verify`)**：
   * 限 `STAFF` 或 `ORGANIZER` 呼叫。原子更新 `status = 'USED'`（條件 `WHERE status = 'UNUSED'`），回傳核銷結果與時間。

---

### 4.2 模組 B：雲地混合推論、Guardrails 與 Agent/MCP 平台

1. **GPU 算力估算與 vLLM 部署 (`deploy/vllm/`)**：
   * 提供 `docker-compose.gpu.yml` 部署量化模型（例如 `Qwen2.5-7B-Instruct-AWQ` 或 `Llama-3.1-8B-Instruct-AWQ`）。
   * 明確配置 `--gpu-memory-utilization 0.85`、`--max-model-len 8192` 與 `--max-num-seqs 32`。
   * 撰寫 VRAM 估算腳本 (`scripts/estimate_vram.py`)：計算模型權重、KV Cache（依據層數、Hidden Size、序列長度與併發數）及 CUDA Context 記憶體占用，並對比地端租賃與雲端 API 成本曲線。
2. **模型路由與 Guardrails (`app/ai/gateway.py`)**：
   * **輸入護欄**：正則與 NER 規則遮罩 PII（如 `0912-345-678` -> `[PHONE_MASKED]`）；偵測常見 Prompt Injection 關鍵特徵並攔截。
   * **路由策略**：簡單分類、活動草稿結構化抽取路由至「地端 vLLM」；複雜多步推理或地端超時時路由至「雲端 LLM API」。
   * **LLMOps 監控**：記錄每次推論之 `model_name`, `prompt_tokens`, `completion_tokens`, `ttft_ms`, `total_latency_ms`, `estimated_cost_usd`, `guardrail_triggered`。
3. **RAG 與受控 Agent (`app/ai/agent.py`)**：
   * 將各活動的 `policy_text` 切塊（Chunking）並存入 PostgreSQL `pgvector` 資料表（`document_chunks`），支援按 `event_id` 過濾的混合檢索。
   * 提供受控 Tools：`get_event_availability(event_id)`、`get_my_orders(current_user_id)`、`draft_event_schema(natural_language_prompt)`。
4. **MCP Server 整合 (`app/mcp/server.py`)**：
   * 實作標準 Model Context Protocol (MCP) Server（支援 Stdio / SSE），暴露唯讀資源（活動營運指標、異常訂單摘要）與受控工具（查詢活動 FAQ、產生營運日報草稿），供外部 AI Client 或開發環境直接串接。

---

### 4.3 模組 C：ETL 資料管線、湖倉與 ML 預測

1. **Lakehouse 目錄結構 (`data_lake/`)**：
   * `bronze/`：從 PostgreSQL 增量抽取的原始 Parquet 檔案（依日期分區 `dt=YYYY-MM-DD`）。
   * `silver/`：清洗、去重、遮罩個資並關聯活動屬性的標準化寬表（透過 DuckDB SQL 轉換）。
   * `gold/`：聚合特徵表（每小時搶購速率、開賣前 10 分鐘轉化率、歷史退票率、星期與時段特徵）。
2. **ML 預測模型 (`app/ml/`)**：
   * 訓練 LightGBM 模型預測「活動開賣後 24 小時內完售機率」與「異常高頻退票／黃牛行為風險評分」。
   * 提供批次推論腳本與內部 API（`GET /api/v1/events/{id}/forecast`），並記錄特徵偏移與預測準確度監控指標。

---

## 5. 四週密集實作里程碑 (4-Week Execution Roadmap)

### 第 1 週：交易核心、防超賣引擎與整合測試
* **Day 1-2**：初始化 FastAPI 專案結構、設定 Ruff/Pytest、設計 PostgreSQL Schema 並完成 Alembic 初始 Migration 與 Seed 資料。
* **Day 3-4**：實作 JWT 認證、RBAC 權限裝飾器、活動/票種管理 API，以及具備 `Idempotency-Key` 與原子庫存扣減的搶購下單 API。
* **Day 5-6**：實作金流 Webhook（含簽章驗證與事件去重）、逾時未付自動釋放排程、票券核銷 API 與 `audit_logs`。
* **Day 7**：撰寫完整 `pytest` 整合測試（重點測試併發超賣、重複下單、逾時與付款競態條件、重複核銷），確保測試全數通過。

### 第 2 週：容器化、AWS 雲端部署、Cloudflare 防護與 CI/CD
* **Day 8-9**：撰寫多階段 `Dockerfile` 與 `docker-compose.yml`（FastAPI + Postgres + Redis），完成本地全套容器化聯調與簡單併發壓測腳本驗證。
* **Day 10-11**：建立 AWS 基礎設施（設定 Budgets 帳單警報、RDS PostgreSQL 私有網路、EC2 實例、S3 儲存桶與 IAM 最小權限）。
* **Day 12-13**：將服務部署至 EC2，網域接入 Cloudflare，設定 SSL/TLS、WAF 規則與搶購端點 Rate Limiting；將 EC2 Security Group 收斂為僅允許 Cloudflare IP 網段連入。
* **Day 14**：建立 GitHub Actions CI/CD Pipeline（Push 自動執行 Lint 與 Pytest，合併至 `main` 自動部署至 EC2），並補齊結構化 Log 與健康檢查。

### 第 3 週：vLLM 量化推論、Guardrails、RAG 與 MCP 整合
* **Day 15-16**：實作 AI Gateway（雲地模型路由、PII 遮罩、Prompt Injection 防護與 LLMOps 指標記錄）；撰寫 vLLM 部署配置與 `estimate_vram.py` 算力成本估算工具。
* **Day 17-18**：啟用 `pgvector`，實作活動政策文件切塊向量化管線與 RAG 檢索端點；實作「自然語言活動草稿助手（Structured Output）」。
* **Day 19-20**：建立客服／營運 Agent（整合權限隔離的查單與餘票查詢 Tool）以及標準 MCP Server。
* **Day 21**：建立 AI 評估測試集（Eval Dataset），自動化測試 RAG 檢索命中率、PII 遮罩有效性、越權攔截與地端失敗自動降級雲端機制。

### 第 4 週：ETL 湖倉管線、ML 預測模型與作品集交付
* **Day 22-23**：建置增量 ETL 管線，將交易資料抽取至 `bronze` Parquet，並使用 DuckDB 建立 `silver` 與 `gold` 湖倉特徵表。
* **Day 24-25**：訓練並封裝 LightGBM 需求與風險預測模型，串接預測 API 並加入基礎數據與模型漂移監控紀錄。
* **Day 26-27**：全系統端到端（E2E）回歸測試，檢查安全設定、清除硬編碼敏感資訊、驗證免費／低成本資源自動清理機制。
* **Day 28**：撰寫高品質 `README.md`（包含系統架構圖、VRAM 與雲地成本分析表、防超賣壓測數據、AI Guardrails 設計說明與架構 Trade-off）。

---

## 6. 建議專案目錄結構

```text
flashtix/
├── alembic/                  # 資料庫 Migration 版本控制
├── app/
│   ├── api/v1/               # FastAPI 路由 (orders, events, tickets, webhooks, ai, analytics)
│   ├── core/                 # 設定、安全認證、Log、Middleware、例外處理
│   ├── db/                   # SQLAlchemy Session、Base、Models
│   ├── services/             # 確定性核心業務邏輯 (搶購鎖定、狀態機、核銷、排程)
│   ├── ai/                   # LLM Gateway、Guardrails、RAG、Agent Tools、LLMOps 指標
│   ├── mcp/                  # Model Context Protocol (MCP) Server 實作
│   └── ml/                   # ETL 抽取腳本、DuckDB 轉換 SQL、LightGBM 訓練與推論
├── data_lake/                # 本地開發用 Lakehouse 目錄 (bronze / silver / gold)
├── deploy/
│   ├── nginx/                # 反向代理設定
│   └── vllm/                 # vLLM GPU 容器配置與量化啟動腳本
├── scripts/
│   ├── estimate_vram.py      # GPU VRAM 與雲地推論成本估算工具
│   ├── load_test.py          # 併發搶購防超賣壓測腳本
│   └── eval_ai.py            # RAG / Guardrails 自動化評估腳本
├── tests/                    # pytest 單元與整合測試
├── .github/workflows/        # GitHub Actions CI/CD 流程
├── docker-compose.yml        # 核心服務編排
├── Dockerfile
├── pyproject.toml            # 依賴與 Ruff / Pytest 設定
└── SPEC.md                   # 本技術規格書
```