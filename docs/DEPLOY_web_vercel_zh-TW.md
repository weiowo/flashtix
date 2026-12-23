# Demo 前端部署（Vercel）＋ 後端需要新增的環境變數

前端在 `web/`（Next.js App Router + TypeScript + Tailwind），部署成 Vercel 上的**獨立專案**，
透過瀏覽器直接呼叫 Render 上的 API（`https://flashtix-api.onrender.com`）。

```
瀏覽器 ──(HTTPS, Authorization: Bearer <JWT>)──▶ Render: flashtix-api ──▶ Neon Postgres
   ▲
   └── Vercel: 靜態頁面 + JS（web/）
```

---

## 1. 合併後先更新 Render（後端）

這個 PR 新增了幾個環境變數。`render.yaml` 已經寫好，但**既有服務不一定會自動套用**，
請到 Render Dashboard → `flashtix-api` → **Environment** 確認／新增：

| 變數 | 值 | 說明 |
|---|---|---|
| `CORS_ORIGINS` | `https://<你的專案>.vercel.app` | **必填**，否則瀏覽器會擋掉前端的請求。多個網址用逗號分隔（例如再加 `http://localhost:3000` 方便本機開發）。不能填 `*`，正式環境會拒絕啟動。不要加結尾斜線。 |
| `DEMO_PAYMENTS_ENABLED` | `true` | 開放「模擬付款」按鈕。程式預設是 `false`；沒設定時前端按付款會顯示「這個環境沒有開放模擬付款」。 |
| `LLM_DAILY_BUDGET_USD` | `0.2` | 全站每日 AI 花費上限（原本 1.0）。US$5 額度約可撐 25 天以上。 |
| `LLM_USER_REQUESTS_PER_MINUTE` | `2` | 每人每分鐘 AI 次數上限。 |
| `LLM_USER_REQUESTS_PER_DAY` | `10` | 每人每天 AI 次數上限（Agent 每一輪各算一次）。 |

改完環境變數 Render 會自動重新部署。驗證 CORS：

```bash
curl -i -X OPTIONS https://flashtix-api.onrender.com/api/v1/orders \
  -H "Origin: https://<你的專案>.vercel.app" \
  -H "Access-Control-Request-Method: POST" \
  -H "Access-Control-Request-Headers: authorization,idempotency-key,content-type"
# 預期：200，且有 access-control-allow-origin: https://<你的專案>.vercel.app
```

> 小提醒：Vercel 每個 Preview 部署的網址都不同，`CORS_ORIGINS` 只會放行你列出的網址，
> 所以 Preview 網址打 API 會被擋——這是預期行為。要測 Preview 時，暫時把那個網址加進去即可。

---

## 2. 建立 Vercel 專案

1. 登入 [vercel.com](https://vercel.com) → **Add New… → Project** → Import `weiowo/flashtix`
   （私有 repo：第一次需要授權 Vercel GitHub App 存取這個 repo）。
2. **Root Directory** 選 `web`（最重要的一步：repo 根目錄是 Python 後端）。
   Framework Preset 會自動偵測為 Next.js；Build / Install 指令維持預設。
3. **Environment Variables** 新增：

   | Name | Value |
   |---|---|
   | `NEXT_PUBLIC_API_BASE_URL` | `https://flashtix-api.onrender.com` |

   `NEXT_PUBLIC_` 開頭的變數會在 **build 時**寫進前端 JS；之後改了值要 **Redeploy** 才會生效。
   它是公開資訊（瀏覽器本來就看得到要打哪個 API），不是機密。
4. **Deploy**。完成後拿到 `https://<專案>.vercel.app`，回到第 1 步把它填進 Render 的 `CORS_ORIGINS`。
5. （選用）Settings → Git → **Ignored Build Step** 填
   `git diff --quiet HEAD^ HEAD -- .`，只有 `web/` 有變動時才重新部署前端，省 build 次數。

---

## 3. 本機開發

```bash
# 後端（另一個終端機）
CORS_ORIGINS=http://localhost:3000 DEMO_PAYMENTS_ENABLED=true uv run uvicorn app.main:app --reload

# 前端
cd web
cp .env.example .env.local        # 把網址改成 http://localhost:8000
npm install
npm run dev                       # http://localhost:3000
npm run lint && npm run build     # 送 PR 前檢查
```

---

## 4. 設計重點

- **冷啟動**：Render 免費方案閒置 15 分鐘會休眠。網站一打開就打 `/health`，
  超過 2.5 秒沒回應就顯示「正在喚醒伺服器」與秒數；醒來之前不送其他請求。
- **Idempotency-Key**：每次「購買嘗試」由前端產生一組 UUID，重試沿用；改了票種或數量才換新的。
  「⚡ 模擬連點 ×3」會同時送出 3 個相同 key 的請求，畫面上可以看到 1 個 `201` + 2 個 `200 重放`。
- **模擬付款**：`POST /orders/{id}/demo-pay` 組出一個假的「付款成功」事件，交給和金流 webhook
  **同一個函式**處理（鎖訂單 → `payment_events` 去重 → 發票）。`event_id` 由訂單 ID 決定，所以重複按也只會付一次。
- **AI 成本**：所有限制都在呼叫模型之前檢查；未登入的請求在認證那層就被擋（401），連 AI 模組都進不去。
  「政策搜尋」只做檢索、不呼叫 LLM，可以放心讓訪客玩。
- **Token 存在 localStorage**：Demo 用、跨網域（Vercel ↔ Render）最簡單的做法。正式產品會改成
  同網域的 HttpOnly cookie（例如用 Next.js Route Handler 當 BFF 轉發），降低 XSS 偷 token 的風險；
  改用 cookie 後還要加 CSRF 防護。目前的緩解：token 60 分鐘過期、訪客帳號只有 USER 角色。

---

## 5. 營運注意

- 示範活動的庫存不多（VIP 10、General 100），付款後的票不會回到庫存。訪客多的話可以用主辦方帳號
  另建活動，或在 Neon 上直接調整 `ticket_types.available_quantity`。
- seed 帳號的密碼**不要**放在前端或 README；訪客一律自行註冊（只會是 USER 角色）。
