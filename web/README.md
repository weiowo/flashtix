# FlashTix Web Demo

FlashTix 搶票 API 的互動 Demo 前端：Next.js（App Router）+ TypeScript + Tailwind CSS。

- 「⚡ 一鍵試玩」：在瀏覽器產生專屬訪客帳號（`guest-<隨機>@demo.flashtix.dev` + 隨機強密碼）→ 呼叫公開註冊 API → 自動登入。
  帳密存在 localStorage，下次回來是同一個帳號；可「換一個新的訪客帳號」，登入頁也有「自動填入訪客帳號」。
  刻意不用共用的 demo 帳號：大家會看到彼此的訂單、共用每人的 AI 額度。後端對註冊做每 IP 限流（預設每小時 20 次），登入也有（預設每 15 分鐘 30 次）。
- 註冊 / 登入（自行註冊一律是 USER）
- 活動頁：每 5 秒更新的即時餘票、購買（每次購買嘗試一組 `Idempotency-Key`，可「模擬連點 ×3」）
- 我的訂單：狀態與付款倒數、模擬付款
- 我的票券：票券代碼 + QR Code
- 政策搜尋（不呼叫 LLM）、AI 問答（需登入、有每日上限）
- 「運作原理」：防超賣、冪等、逾時釋放、付款去重的白話說明
- Render 冷啟動時顯示「正在喚醒伺服器」

```bash
cp .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL
npm install
npm run dev
```

部署（Vercel，Root Directory = `web`）與後端需要的環境變數：見 [`../docs/DEPLOY_web_vercel_zh-TW.md`](../docs/DEPLOY_web_vercel_zh-TW.md)。

| 檔案 | 用途 |
|---|---|
| `src/lib/api.ts` | 唯一的 API 入口：base URL、token、統一錯誤格式 |
| `src/lib/server-status.tsx` | 喚醒 Render：輪詢 `/health`，提供 `ready` 狀態給其他元件 |
| `src/lib/auth.tsx` | 登入狀態（JWT 存 localStorage）、一鍵試玩流程 |
| `src/lib/guest.ts` / `src/components/guest.tsx` | 訪客帳號的產生 / 儲存、一鍵試玩按鈕、帳密小卡 |
| `src/components/event/buy-panel.tsx` | 購買流程與 Idempotency-Key 展示 |
| `src/components/how-it-works.tsx` | 設計說明卡片 |
