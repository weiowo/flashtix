# 第 1 週學習筆記：交易核心

> 這份筆記對應 commit `feat: implement week 1 transactional core`。
> 因為時間關係，這部分是 Claude 先寫好的，這份筆記是給你回頭補理解用的。
> 建議照「閱讀順序」看程式碼，每一節最後都有「自我檢查」問題。

---

## 0. 先跑起來

```bash
docker compose up -d                 # 啟動 Postgres + Redis
uv run alembic upgrade head          # 建表
uv run python -m scripts.seed        # 建測試資料（可重複執行）
uv run uvicorn app.main:app --reload # 啟動 API
```

打開 http://127.0.0.1:8000/docs ，右上角 **Authorize** 可以貼 token。

Seed 帳號（密碼都是 `password123`）：

| Email | 角色 |
|---|---|
| user@flashtix.dev | USER（買票） |
| organizer@flashtix.dev | ORGANIZER（辦活動、核銷自己活動的票） |
| staff@flashtix.dev | STAFF（核銷任何活動的票） |
| admin@flashtix.dev | ADMIN（什麼都能管） |

跑測試：`uv run pytest -v`（會自動建立獨立的 `flashtix_test` 資料庫，不影響開發資料）

---

## 1. 整體架構：分三層

```
HTTP 請求
  ↓
app/api/v1/*.py      路由層：解析請求、檢查權限、呼叫 service、組回應
  ↓
app/services/*.py    業務邏輯層：搶購、付款、核銷、逾時釋放（不知道 HTTP 的存在）
  ↓
app/db/models.py     資料層：SQLAlchemy model ↔ PostgreSQL
```

**為什麼要分層？** service 不依賴 HTTP，所以：
- 排程（沒有 HTTP 請求）也能直接呼叫 `release_expired_orders()`
- 測試可以直接測 service
- 第 3 週的 AI Agent 要「查訂單」時，呼叫的也是同一套 service，規則只寫一次

**錯誤怎麼回傳？** service 丟 `ConflictError("sold out")` 這種業務例外（`app/core/errors.py`），
由 `main.py` 統一轉成 `{"error": {"code": "conflict", "message": "..."}}` + 對應的 HTTP 狀態碼。

---

## 2. 閱讀順序

| # | 檔案 | 重點 |
|---|---|---|
| 1 | `app/core/security.py` | 密碼雜湊（Argon2）、JWT 簽發與驗證 |
| 2 | `app/api/deps.py` | `get_current_user`、`require_roles`（RBAC） |
| 3 | `app/api/v1/auth.py` | 註冊、登入 |
| 4 | `app/api/v1/events.py` | 活動與票種管理（含「只能管自己的活動」） |
| 5 | **`app/services/orders.py`** | ⭐ 本週最重要：防超賣下單 + 逾時釋放 |
| 6 | **`app/services/payments.py`** | ⭐ Webhook 驗簽、去重、狀態判斷 |
| 7 | `app/services/tickets.py` | 核銷（條件式原子更新） |
| 8 | `app/core/request_id.py` | X-Request-ID middleware、ContextVar |
| 9 | `app/main.py` | 把所有東西組起來；lifespan 啟動排程 |
| 10 | `tests/test_orders.py` 等 | 看測試就知道每個功能「保證了什麼」 |

---

## 3. 認證與權限（Day 3-4）

### 密碼雜湊（`security.py`）

- **絕不存明碼**。資料庫外洩時，攻擊者拿到的是雜湊值。
- 用 **Argon2id**：故意設計得「很慢、很吃記憶體」，讓暴力破解成本極高。MD5 / SHA256 太快，不適合密碼。
- 雜湊結果內含隨機 **salt**：同一個密碼雜湊兩次結果不同，攻擊者無法用「預先算好的表」反查。

### JWT（JSON Web Token）

登入成功後發一個 token，之後每個請求帶 `Authorization: Bearer <token>`。

```
eyJhbGciOi...  .  eyJzdWIiOiI0Ii...  .  SflKxwRJSMeKKF2QT4...
    header             payload（sub=使用者id, role, exp=過期時間）    簽章
```

- payload 只是 base64 編碼，**任何人都看得到內容**，所以不放敏感資料
- 簽章用 `JWT_SECRET` 產生：改了 payload（例如把 role 改成 ADMIN）簽章就對不上 → 401
- `get_current_user` 每次還是回資料庫查使用者：角色被調整後，舊 token 的 role 不會被信任

### RBAC（角色權限）

```python
@router.post("")
async def create_event(..., user: OrganizerOrAdmin): ...
```

`OrganizerOrAdmin` = `Depends(require_roles(ORGANIZER, ADMIN))`：角色不符直接 403，路由函式根本不會執行。

另外還有「**資源層級**」的權限：ORGANIZER 只能改**自己的**活動（`_get_owned_event`）、
只能核銷**自己活動**的票。角色對了不代表每筆資料都能動。

### 小細節

- 登入失敗時「帳號不存在」和「密碼錯」回一樣的訊息 → 不讓人探測哪些 email 有註冊
- 查別人的訂單回 **404** 而不是 403 → 不洩漏「這張訂單存在」
- 自行註冊一律是 USER → 不能註冊時自己指定成 ADMIN

**自我檢查**
1. 為什麼 JWT 的 payload 不能放密碼？
2. 如果 `JWT_SECRET` 外洩，會發生什麼事？
3. `require_roles` 回傳的是什麼？為什麼它是「回傳函式的函式」？

---

## 4. ⭐ 防超賣下單（`services/orders.py` → `create_order`）

### 天真的寫法為什麼會超賣

```python
tt = await db.get(TicketType, id)
if tt.available_quantity >= qty:          # ① 讀
    tt.available_quantity -= qty          # ② 改
    await db.commit()                     # ③ 寫
```

兩個請求同時在 ① 讀到「剩 1 張」，都通過檢查，都扣 → 剩 -1。這叫 **race condition（競態條件）**。

### 我們的寫法：原子條件更新

```sql
UPDATE ticket_types
SET available_quantity = available_quantity - :qty
WHERE id = :id AND available_quantity >= :qty
RETURNING price
```

「檢查」和「扣減」在**同一條 SQL** 裡。Postgres 更新一列時會鎖住那一列，
第二個請求要等第一個完成後**重新檢查 WHERE 條件**，此時已經不成立 → 影響 0 列 → 回 409。

### 完整流程（對照程式碼的編號）

| 步驟 | 做什麼 | 為什麼 |
|---|---|---|
| (0) | `SELECT ... FROM users WHERE id = :me FOR UPDATE` | 鎖住「自己」這一列：**同一個人**的請求排隊，不同人互不影響 |
| (1) | 查冪等鍵 | 同一個 key 已經建過單 → 直接回傳舊訂單（HTTP 200 + `Idempotent-Replayed: true`） |
| (2)(3) | 驗證活動已發佈、票種屬於該活動、在開賣時間內 | |
| (4) | 個人購買上限：已買（PENDING+PAID）+ 這次 ≤ `max_per_user` | 因為 (0) 鎖了使用者，同一人同時送 5 筆也不會一起通過 |
| (5) | 逐一原子扣庫存，**依票種 id 排序** | 所有交易用相同順序鎖列 → 避免**死結（deadlock）** |
| (6) | 建立訂單、寫 audit log、commit | 任何一步失敗 → 全部 rollback（包含前面已扣的庫存） |

### 三道防線

1. 原子條件更新（主要防線）
2. 單一 transaction（多票種時全有或全無）
3. 資料庫 `CHECK (available_quantity >= 0)`（程式寫錯時的保險）

### 冪等鍵（Idempotency-Key）

前端在使用者按下「購買」時產生一個 UUID。網路斷線重試時帶**同一個** key：

- 同 key + 同內容 → 回傳原訂單，不重複扣庫存
- 同 key + 不同內容 → 422（前端有 bug 或被濫用）
- 唯一性是 `(user_id, idempotency_key)`：不同使用者用到同一個 key 互不影響

**自我檢查**
1. 步驟 (0) 如果拿掉，`test_concurrent_orders_respect_max_per_user` 為什麼會失敗？
2. 兩個交易：A 先扣票種 1 再扣票種 2，B 先扣票種 2 再扣票種 1，會發生什麼事？
3. 冪等重放時，為什麼用 `commit()` 而不是 `rollback()` 結束交易？（提示：看 `expire_on_commit` 與 rollback 對已載入物件的影響）

---

## 5. ⭐ 金流 Webhook（`services/payments.py`）

```
POST /api/v1/webhooks/payment
X-Signature: <HMAC-SHA256(secret, 原始 body) 的 hex>
{"event_id": "evt_123", "order_id": 42, "status": "succeeded"}
```

### 處理順序

1. **驗簽**（在 parse JSON 之前）：用共享密鑰重算 HMAC，`hmac.compare_digest` 比對。
   一定要用**原始 bytes**：parse 再序列化，空白或欄位順序一變簽章就對不上。
2. **鎖訂單**（`SELECT ... FOR UPDATE`）：和逾時排程互斥。
3. **判斷結果**（純規則，不交給 LLM）：

   | 訂單狀態 | 結果 |
   |---|---|
   | PENDING | `PROCESSED`：轉 PAID、發票券 |
   | EXPIRED | `NEEDS_REFUND`：錢收了但票已釋放 → 寫 audit log 給人工退款 |
   | 其他 | `IGNORED` |

4. **去重**：`INSERT ... ON CONFLICT (external_event_id) DO NOTHING RETURNING id`。
   沒拿到 id = 這個事件處理過了 → 回 `{"result": "duplicate"}`（仍是 200，叫金流商別再重送）。

### 票券代碼為什麼不用流水號

`ticket_code` 用 `secrets.token_hex(8)` 產生 16 碼隨機值。
如果用 1、2、3…，拿到自己的票就能猜出別人的票（**可列舉**），還能推算賣了幾張。

**自我檢查**
1. 如果用 `==` 比對簽章而不是 `compare_digest`，可能被怎麼攻擊？
2. 為什麼重複事件要回 200 而不是 409？
3. 金流商同時送 10 次同一個事件（`test_concurrent_duplicate_webhooks`），是哪一行保證只處理一次？

---

## 6. 逾時釋放（`release_expired_orders`）

```sql
UPDATE orders SET status = 'EXPIRED'
WHERE id IN (
  SELECT id FROM orders
  WHERE status = 'PENDING' AND expires_at < now()   -- 用到 partial index
  LIMIT 500
  FOR UPDATE SKIP LOCKED
)
RETURNING id
```

再把這些訂單的數量按票種加總，加回 `available_quantity`。全部在同一個 transaction。

**`FOR UPDATE SKIP LOCKED`** 是重點：
- 多個 worker 同時跑 → 各拿各的，不會重複釋放（重複釋放 = 庫存被多加 = 超賣）
- 某張訂單正被 webhook 鎖住付款中 → **跳過**，不等待也不搶。下一輪它已經是 PAID，不會被選到

排程本身（`services/scheduler.py`）是一個簡單的 asyncio 迴圈，在 `main.py` 的 `lifespan` 啟動，
每 30 秒跑一次。用 `RUN_SCHEDULER=false` 可以關掉（測試時就是關掉的）。

**自我檢查**
1. 拿掉 `SKIP LOCKED`（只留 `FOR UPDATE`）會怎樣？拿掉整個 `FOR UPDATE` 又會怎樣？
2. 為什麼「付款」和「逾時」可能同時發生？`test_release_skips_order_locked_by_payment` 模擬的是什麼情境？

---

## 7. 核銷（`services/tickets.py`）

```sql
UPDATE tickets SET status = 'USED', used_at = now(), verified_by = :staff
WHERE ticket_code = :code AND status = 'UNUSED'
RETURNING used_at
```

跟防超賣同一個招式：條件寫在 WHERE 裡。10 個閘口同時掃同一張票，只有一個拿得到 `RETURNING` 的結果。

---

## 8. 可觀測性（Day 5-6 的一部分）

- **X-Request-ID**：每個請求一個 ID（沒帶就自動產生），回應 header 會回傳，也寫進 `audit_logs.request_id`。
  出問題時用這個 ID 就能串起同一個請求的所有紀錄。
- **ContextVar**：像「每個請求各自一份的全域變數」。async 環境下不能用普通全域變數（請求會互相蓋掉）。
- **audit_logs**：誰（actor_id，NULL = 系統排程）在什麼時候對什麼做了什麼。和業務變更**同一個 transaction**，
  不會出現「訂單改了但沒有紀錄」。

---

## 9. 測試（Day 7）

```
tests/
├── conftest.py       測試資料庫、每個測試後清空、建立使用者／活動的工廠
├── helpers.py        下單、送 webhook（自動簽章）等小工具
├── test_auth.py      註冊／登入／token／request id
├── test_events.py    活動管理與權限
├── test_orders.py    ⭐ 下單、冪等、上限、併發超賣
├── test_payments.py  ⭐ webhook、去重、逾時釋放、付款與逾時的競態
└── test_tickets.py   核銷與重複核銷
```

**為什麼用真的 Postgres 而不是 mock？** 我們要測的正是交易、鎖、約束、`SKIP LOCKED`
這些資料庫行為，mock 測不出來。

**併發測試怎麼做到的？** `asyncio.gather(...)` 同時送出 50 個請求，它們會各自拿連線池裡的連線，
在 Postgres 裡真的同時執行。

| 測試 | 證明了什麼 |
|---|---|
| `test_concurrent_buyers_never_oversell` | 50 人搶 10 張 → 恰好 10 個 201、40 個 409、庫存 0 |
| `test_concurrent_retries_with_same_key_create_one_order` | 同一人連點 10 次 → 只有 1 張訂單 |
| `test_concurrent_orders_respect_max_per_user` | 同一人同時下 5 筆 → 不超過個人上限 |
| `test_concurrent_duplicate_webhooks` | 同一事件同時來 10 次 → 只發一組票 |
| `test_release_skips_order_locked_by_payment` | 付款中的訂單不會被排程釋放 |
| `test_concurrent_scans_only_one_succeeds` | 同一張票同時掃 10 次 → 只有 1 次成功 |

**動手練習（推薦！）**：把 `orders.py` 裡的 `TicketType.available_quantity >= qty` 條件拿掉，
跑 `uv run pytest tests/test_orders.py -v`，看看哪些測試失敗、錯誤訊息是什麼，然後再改回來。
（提示：資料庫的 CHECK 約束還在，所以不會真的超賣，但會變成 500 錯誤。這就是「最後一道防線」。）

---

## 10. 刻意的取捨與已知限制

| 項目 | 目前做法 | 之後可能改成 |
|---|---|---|
| 排程 | API 程序內的 asyncio 迴圈 | 獨立 worker（arq / Celery）；SKIP LOCKED 讓多實例本來就安全 |
| 冪等比對 | 比對 event_id + items | 存 request body 的 hash 來比對 |
| 付款金額 | 沒有比對 webhook 的 amount 與訂單金額 | 金額不符 → NEEDS_REFUND |
| PENDING 但已過 expires_at 才付款 | 接受（排程還沒釋放，庫存仍保留著） | 依商業規則決定是否拒絕 |
| 已 PAID 又收到另一筆付款 | IGNORED | 可能是重複扣款，應標記人工處理 |
| Webhook 失敗時 | 金流商重送 | 加上 dead-letter / 重試佇列 |
| 搶購尖峰 | 每個請求都打 DB | 第 2 週：Cloudflare rate limit、Redis 限流 |

---

## 11. 這次新增的套件

| 套件 | 用途 |
|---|---|
| `pyjwt` | 簽發／驗證 JWT |
| `argon2-cffi` | Argon2 密碼雜湊 |
| `email-validator` | 讓 Pydantic 的 `EmailStr` 能驗證 email 格式 |

---

## 12. 壓測（`scripts/load_test.py`）

```bash
uv run uvicorn app.main:app                       # 另開一個終端機先啟動 API
uv run python -m scripts.load_test                # 500 人搶 100 張
uv run python -m scripts.load_test --buyers 300 --tickets 50 --double-click   # 每人連點兩次
```

腳本直接在資料庫建立活動和買家（準備工作不計時），然後讓所有買家**同時**下單，最後回資料庫驗證。

### 結果（MacBook 本機：API 單一程序、Postgres 在 Docker、壓測 client 都在同一台）

| 情境 | 結果 | 吞吐量 | 延遲 p50 / p95 |
|---|---|---|---|
| 500 人搶 100 張 | 201 × 100、409 × 400 | ~400 req/s | ~0.8 s / ~1.2 s |
| 300 人各連點兩次（同一個 Idempotency-Key）搶 50 張 | 201 × 50、**200（重放）× 50**、409 × 500 | ~490 req/s | ~0.75 s / ~1.2 s |

兩種情境的資料庫驗證都是：**成功訂單 = 票數、剩餘庫存 = 0、沒有人有兩筆訂單、沒有 5xx。**

### 過程中學到的事（面試可以講的故事）

**1. 先懷疑自己的量測工具。** 第一次測出來只有 66 req/s、p50 3.8 秒。我先猜是「熱門列鎖競爭」：
所有人都在更新**同一列**庫存，交易全部排隊等那一列的鎖。於是加了 fast-fail 優化，結果**數字完全沒變**。

量測推翻了猜測，所以改去量 baseline：連最簡單的 `/health` 也只有 77 req/s，但單一請求只要 3 ms。
換用 Apache Bench（`ab`）測同一台 server：**8,577 req/s**。真正的瓶頸是**壓測 client 自己**
（httpx 的連線池在幾百個同時請求下很慢）。換成 aiohttp 之後才量到 server 的真實表現（~400 req/s）。

> 教訓：數字不合理時，先確認量測工具本身沒問題；改了沒效果，就代表原本的假設錯了，要回頭找證據。

**2. 熱門列（hot row）與 fast-fail。** 搶票時所有交易都要更新同一列庫存，Postgres 會讓它們**排隊**拿那一列的鎖。
賣完之後，後面的人其實注定失敗，卻還是要排隊才知道。fast-fail 的做法是先用**不加鎖的讀取**看一眼庫存：
已經是 0 就直接回 409，不去排隊。

| A/B（各跑 3 次，換成正確的 client 之後） | 吞吐量 | p95 |
|---|---|---|
| 沒有 fast-fail | ~341 req/s | ~1,410 ms |
| 有 fast-fail | ~406 req/s | ~1,200 ms |

提升約 19%。**它只是優化，不是防超賣的保證**：不加鎖讀到的值可能過時，真正的判斷仍然是原子條件更新。
讀到過時的「還有票」，頂多是去 UPDATE 時失敗；永遠不會因此超賣。
另外它必須放在**冪等檢查之後**：已經成功的訂單重送時，即使現在賣完了，也要拿回原訂單（回 200，不是 409）。

**3. 還能更快嗎？** 剩下的時間主要花在單一 Python 程序的 CPU（JSON、Pydantic、ORM）。可以再做：
- 多開幾個 uvicorn worker（但每個 worker 都有自己的 DB 連線池，總連線數要算好，見 §1 的連線池）
- Redis 預扣庫存當前置閘門（規格書提到的 Redis），賣完後的請求連資料庫都不用碰
- 在 Cloudflare / API Gateway 層做排隊與限流（規格書第 2 週）

**自我檢查**
1. fast-fail 讀到過時的庫存，會不會造成超賣？為什麼？
2. 為什麼 fast-fail 要放在冪等檢查之後？
3. 測出來的數字很差時，你會先做什麼？
