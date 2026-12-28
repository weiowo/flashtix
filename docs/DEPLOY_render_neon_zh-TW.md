# 部署到 Render（API）＋ Neon（PostgreSQL）——免費方案

這份文件帶你從零把 FlashTix 部署到公開網路：API 跑在 **Render 的免費 Docker Web Service**，資料庫用 **Neon 的免費 PostgreSQL（含 pgvector）**。全程不需要信用卡，也不需要把任何機密寫進 repo。

> 部署後的架構：
> `瀏覽器 / curl ──HTTPS──▶ Render（flashtix-api 容器，新加坡）──TLS──▶ Neon Postgres（AWS 新加坡）`

---

## 0. 事前準備

- GitHub repo `weiowo/flashtix` 維持 **private**，不需要改成公開；Render 會透過 GitHub App 取得讀取權限
- 本機能跑 `uv`（之後要從筆電對 Neon 灌示範資料）
- 想好一組**示範帳號密碼**（下面稱 `SEED_PASSWORD`），因為服務會公開在網路上，**不能沿用本機的 `password123`**

---

## 1. Neon：建立資料庫

1. 到 <https://neon.com> 註冊並登入
2. **Create project**
   - Project name：`flashtix`
   - Postgres version：**16**（跟本機 `pgvector/pgvector:pg16`、CI 一致；17 也能用）
   - Region：**AWS Asia Pacific (Singapore)**（`aws-ap-southeast-1`，離台灣最近，也和下面 Render 的新加坡區同一地區）
3. 建立後進入專案，按 **Connect**，複製連線字串：
   - **把「Connection pooling」關掉**，複製「直連」字串——主機名稱**不含 `-pooler`**
   - 形狀大概是：
     ```
     postgresql://neondb_owner:npg_xxxxxxxx@ep-xxxx-xxxx.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require
     ```
   - **整串原樣貼上就好**，不用自己改成 `postgresql+asyncpg://`，也不用刪 `sslmode`（理由見下方說明）
4. pgvector：**不用手動做任何事**。migration `a346cfc4aafe` 裡有 `CREATE EXTENSION IF NOT EXISTS vector`，Neon 所有方案都支援 pgvector。
   （想先確認的話，可以在 Neon 的 SQL Editor 執行 `CREATE EXTENSION IF NOT EXISTS vector;`，重複執行無害。）

這串連線字串就是之後的 `DATABASE_URL`，屬於機密：只貼進 Render Dashboard 和你自己的終端機，**不要 commit、不要貼進 issue / PR**。

### 為什麼可以原樣貼上？（程式做了什麼）

Neon 給的是 libpq（psql）格式，直接交給 SQLAlchemy + asyncpg 會出兩個問題：

| Neon 給的 | 問題 | 程式自動轉成 |
|---|---|---|
| `postgresql://` | SQLAlchemy 預設會找 psycopg2（我們沒裝） | `postgresql+asyncpg://` |
| `?sslmode=require` | `asyncpg.connect()` 不認得 `sslmode` 參數 → `TypeError` | `?ssl=require`（asyncpg 的參數名稱） |
| `&channel_binding=require` | asyncpg 也不認得 | 移除（連線仍走 TLS + SCRAM 密碼驗證） |

轉換寫在 `app/core/config.py` 的 `normalize_database_url()`，app 與 Alembic 都經過同一份設定，所以兩邊都適用。測試在 `tests/test_deploy_config.py`。

### 為什麼用「直連」而不是 pooled（`-pooler`）？

- Neon 的 pooled 端點是 PgBouncer **transaction mode**：同一個 client 連線的每個交易可能被分到不同的後端連線
- asyncpg 會為每條連線**快取具名 prepared statement**。Neon 的 PgBouncer 雖然支援 protocol-level prepared statements，但 SQLAlchemy 官方仍建議在 PgBouncer 後面關掉 asyncpg 的 statement cache，Neon 文件也沒有針對 asyncpg 的保證
- 我們只有**單一實例**，SQLAlchemy 自己就有連線池（`pool_size=10`、`max_overflow=20`，最多 30 條），遠低於 Neon 直連的連線上限，**根本不需要 PgBouncer**
- 結論：用直連最單純，也不用調 statement cache。（將來如果要多實例、連線數不夠，再改用 pooled 端點並在 URL 加上 `prepared_statement_cache_size=0`。）

---

## 2. Render：從 Blueprint 建立服務

repo 根目錄的 [`render.yaml`](../render.yaml) 是 Render Blueprint，描述了整個服務：Docker、免費方案、新加坡區、health check `/health`、需要哪些環境變數。

1. 到 <https://render.com> 用 **GitHub 帳號**註冊並登入
2. 讓 Render 讀得到 private repo：
   - Dashboard → **New → Blueprint** → **Connect GitHub**（或在 Account Settings 管理 GitHub 連線）
   - GitHub 會跳出「Install Render」：選 **Only select repositories → `weiowo/flashtix`**（只給這個 repo，權限最小）
   - repo 維持 private，不需要改任何可見度設定
3. 在 New Blueprint 頁面選 `weiowo/flashtix`，branch 選 `main`，Blueprint 名稱隨意（例如 `flashtix`）
4. Render 讀到 `render.yaml` 後會列出要建立的 `flashtix-api`，並要你填 `sync: false` 的變數：

   | 變數 | 要填什麼 |
   |---|---|
   | `DATABASE_URL` | 第 1 步複製的 Neon **直連**字串（原樣貼上） |
   | `ANTHROPIC_API_KEY` | 選填。有 key 就貼上；**留空也能部署**，AI 端點會回 503，售票核心照常運作 |

   其他變數 Blueprint 會自動設定，不用動：
   - `JWT_SECRET`、`PAYMENT_WEBHOOK_SECRET`：Render 自動產生隨機值（`generateValue: true`）
   - `APP_ENV=production`：正式環境模式，若金鑰還是開發預設值，**程式會拒絕啟動**（避免用公開的預設值簽 JWT）
   - `LLM_CLOUD_MODEL=claude-haiku-5-5`、`LLM_DAILY_BUDGET_USD=1.0`、`EMBEDDINGS_ENABLED=true`
   - `TRUSTED_PROXY_COUNT=3`：限流用，從 `X-Forwarded-For` 右邊數第 3 個才是用戶端 IP（Cloudflare → Render → 容器內代理）。Render 沒有正式文件說明層數；設太大可被偽造，設太小所有人會共用同一個額度
   - 不需要 `REDIS_URL`：程式目前沒用到 Redis，不設定也能啟動
   - 不需要 `PORT`：Render 會自動注入，`scripts/start.sh` 會聽 `$PORT`

5. 按 **Apply / Deploy Blueprint**。第一次 build 約 5–10 分鐘（要裝相依套件、把 embedding 模型下載進 image）。
6. 部署 log 裡應該看到：
   ```
   Running upgrade  -> 985e646e4aa0, initial schema
   ...
   Running upgrade 969ae207263b -> a346cfc4aafe, add document_chunks for rag
   Uvicorn running on http://0.0.0.0:10000
   ```

### migration 在哪裡跑？為什麼？

- Render 的 **pre-deploy command 只開放給付費服務**，免費方案不能用；Render Shell / one-off job 免費方案也沒有
- 所以容器啟動指令 [`scripts/start.sh`](../scripts/start.sh) 是：**先 `alembic upgrade head`，再 `exec uvicorn`**
- 這樣安全嗎？
  - 免費方案**只有一個實例**，不會有兩個容器同時跑 migration 互搶
  - `alembic upgrade head` 是冪等的：已是最新版本就什麼都不做，每次冷啟動只多約 1 秒
  - 要注意：Render 部署時，新容器跑 migration 的期間，舊容器還在服務流量 → migration 要**向後相容**（先加欄位、之後再刪），這是零停機部署的通則
  - 想跳過時可設 `RUN_MIGRATIONS_ON_START=false`

---

## 3. 確認服務活著

服務網址在 Render 的服務頁面上方，形如 `https://flashtix-api-xxxx.onrender.com`。下面用 `API` 代表它：

```sh
API=https://flashtix-api-xxxx.onrender.com   # 換成你的網址

curl $API/health          # {"status":"ok"}（不碰資料庫）
curl $API/health/db       # {"status":"ok"}（有連到 Neon；連不到會回 500）
```

瀏覽器打開 `$API/docs` 會看到 Swagger UI。

---

## 4. 灌示範資料（從你的筆電對 Neon 跑）

免費方案沒有 Render Shell，所以直接從筆電連 Neon 執行 seed。**環境變數的優先權高於 `.env`**，所以只要在指令前面帶 `DATABASE_URL`，就會連到 Neon 而不是本機資料庫：

```sh
cd flashtix
export DATABASE_URL='<Neon 直連字串，原樣貼上>'     # 用單引號，避免密碼裡的特殊字元被 shell 解讀
export SEED_PASSWORD='<你自訂的示範密碼>'

uv run alembic upgrade head               # 保險起見；Render 啟動時已經跑過的話這行什麼都不做
uv run python -m scripts.seed             # 建立 4 個示範帳號 + 示範活動（可重複執行，已存在就略過）
uv run python -m scripts.index_policies   # 為活動政策建立向量索引（第一次會在本機下載約 90 MB 的模型）

unset DATABASE_URL SEED_PASSWORD          # 用完清掉，避免之後不小心對 Neon 跑測試或 migration
```

示範帳號（密碼都是你設的 `SEED_PASSWORD`）：

| 帳號 | 角色 |
|---|---|
| `user@flashtix.dev` | 一般使用者 |
| `organizer@flashtix.dev` | 主辦方 |
| `staff@flashtix.dev` | 現場核銷人員 |
| `admin@flashtix.dev` | 管理員 |

> 為什麼不能用預設的 `password123`？服務在公開網路上，任何人都能用 `admin@flashtix.dev / password123` 登入管理員。`scripts/seed.py` 讀 `SEED_PASSWORD`，沒設才用本機預設值。
>
> 注意：已經存在的帳號 seed **不會**改密碼。如果不小心用預設密碼灌進 Neon，最快的修法是在 Neon 刪掉並重建 `neondb` 資料庫（示範資料而已），重新部署（觸發 migration）後再 seed 一次。

---

## 5. 冒煙測試（smoke test）

```sh
API=https://flashtix-api-xxxx.onrender.com
PW='<你的 SEED_PASSWORD>'

# 1) 登入，取得 JWT
TOKEN=$(curl -s $API/api/v1/auth/login -H 'content-type: application/json' \
  -d "{\"email\":\"user@flashtix.dev\",\"password\":\"$PW\"}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2) 看活動與票種（示範活動 id = 1；VIP id = 1、General id = 2）
curl -s $API/api/v1/events
curl -s $API/api/v1/events/1/ticket-types

# 3) 下單：買 2 張 General。Idempotency-Key 至少 8 個字元；同一把 key 重送不會重複下單
curl -s -X POST $API/api/v1/orders \
  -H "Authorization: Bearer $TOKEN" -H 'Idempotency-Key: smoke-test-0001' \
  -H 'content-type: application/json' \
  -d '{"event_id":1,"items":[{"ticket_type_id":2,"quantity":2}]}'
# → 201，status: "PENDING"，expires_at 是 10 分鐘後

# 4) RAG 檢索（不呼叫 LLM、免費）
curl -s -G $API/api/v1/events/1/policy/search --data-urlencode 'q=可以帶寵物嗎'

# 5) AI 端點：沒設 ANTHROPIC_API_KEY 時應回 503「AI 服務目前未啟用」
curl -s -X POST $API/api/v1/ai/classify -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"message":"我要退票"}'
```

（以上流程已在本機用同一個 Docker image、模擬 Neon 格式的連線字串、512 MB 記憶體上限跑過一次。）

不付款的話，10 分鐘後逾時釋放排程會把訂單改成 `EXPIRED` 並把票還回庫存——用 `GET $API/api/v1/orders/<id>` 可以觀察。

---

## 6. 免費方案的限制與注意事項

| 項目 | 狀況 | 影響與對策 |
|---|---|---|
| Render 休眠 | 15 分鐘沒有流量就停機；下一個請求會觸發冷啟動（約 30–60 秒，含拉 image、跑 migration、Neon 喚醒） | **展示前先打一次 `$API/health` 暖機**。第一個請求慢是正常的 |
| Render 時數 | 每個 workspace 每月 750 小時免費實例時數 | 只跑這一個服務就夠全月 |
| Render 記憶體 | 512 MB | 實測（本機 `docker stats`，`--memory=512m`）：閒置約 **117 MiB**；載入 BGE 模型並同時 30 個 RAG 查詢後約 **266 MiB**。有餘裕。若真的 OOM，把 `EMBEDDINGS_ENABLED` 改成 `false`：不載入模型，RAG 端點回 503，售票核心照常 |
| Render CPU | 0.1 CPU | 第一次 RAG 查詢要載入模型，會比較慢；壓測數字不能拿本機的比 |
| Render 無 pre-deploy / Shell / one-off job | 免費方案不提供 | migration 在啟動時跑（見第 2 節）；seed 從筆電跑（見第 4 節） |
| Neon scale-to-zero | 5 分鐘沒有查詢就暫停 compute（免費方案不能關） | 喚醒通常不到 1 秒；`pool_pre_ping=True` 會丟掉失效的舊連線。`/health` 不碰資料庫，所以 Render 的 health check **不會**讓 Neon 一直醒著、吃掉免費時數 |
| Neon 額度 | 每個專案 1 GB 儲存、每月 100 CU-hours（以官方 Plans 頁為準） | 示範資料量非常小，夠用 |
| 逾時釋放排程 | 跑在 API 行程內（每 30 秒），單一實例 OK | 服務休眠時排程也停；醒來後第一輪就會把期間逾時的訂單一次釋放（判斷依據是 `expires_at < now()`，不依賴排程有沒有一直跑） |
| 部署觸發 | `autoDeployTrigger: checksPass` | `main` 有新 commit **且 GitHub Actions CI 全綠**才自動部署 |

---

## 7. 拆除（tear down）

1. **Render**：Dashboard → `flashtix-api` → Settings → 最下方 **Delete Web Service**；再到 Blueprints 刪除 `flashtix` Blueprint
2. **Neon**：專案 → Settings → **Delete project**（資料會一併刪除，無法復原）
3. **GitHub**：GitHub → Settings → Applications → Installed GitHub Apps → **Render** → 移除 `weiowo/flashtix` 的存取權（或整個 Uninstall）
4. 本機：如果 shell 裡還留著 `DATABASE_URL` / `SEED_PASSWORD`，`unset` 掉；Neon 的密碼可以在刪專案前先到 Neon 的 Roles 頁 reset，讓舊字串失效

---

## 附錄：相關檔案

| 檔案 | 作用 |
|---|---|
| `render.yaml` | Render Blueprint（服務定義、環境變數鍵） |
| `scripts/start.sh` | 容器啟動：`alembic upgrade head` → `exec uvicorn --port $PORT` |
| `Dockerfile` | `CMD` 改用 `scripts/start.sh`；HEALTHCHECK 也跟著 `$PORT` |
| `app/core/config.py` | `normalize_database_url()`、正式環境金鑰檢查、`EMBEDDINGS_ENABLED`、`REDIS_URL` 選填 |
| `app/ai/embeddings.py` | `DisabledEmbedder`：關閉 RAG 時回 503 |
| `scripts/seed.py` | 讀 `SEED_PASSWORD` |
