import { Card } from "./ui";

const items = [
  {
    icon: "🎯",
    title: "不會超賣",
    plain: "100 人同時搶最後 1 張票，只會有 1 人搶到。",
    how: "扣庫存只用一句 SQL：「庫存 ≥ 購買數量時才減」。資料庫保證這句話一次只會有一個人成功，沒搶到的人會立刻收到「已售完」，不用排隊。",
    code: "UPDATE ticket_types SET available = available - 2\nWHERE id = 1 AND available >= 2",
  },
  {
    icon: "🔁",
    title: "連點也只會下一張單",
    plain: "網路卡住、手滑連點三下購買鍵，也只會成立一筆訂單、只扣一次庫存。",
    how: "前端在你按下「購買」時產生一組唯一的 Idempotency-Key 一起送出，重試時帶同一組。後端看到用過的 key，就直接回傳原本那張訂單。",
    code: "POST /orders\nIdempotency-Key: 3f1c…\n→ 第 2、3 次：200 + Idempotent-Replayed",
  },
  {
    icon: "⏳",
    title: "沒付款，票會自動放回去",
    plain: "下單後有 10 分鐘付款時間，時間到沒付，票就回到庫存讓別人買。",
    how: "背景排程每 30 秒掃一次逾時訂單，把它標成 EXPIRED 並加回庫存。正在付款的訂單會被鎖住，排程會跳過（SKIP LOCKED），所以不會「付了錢卻被釋放」。",
    code: "SELECT … WHERE status='PENDING'\n  AND expires_at < now()\nFOR UPDATE SKIP LOCKED",
  },
  {
    icon: "🧾",
    title: "付款通知重送也只發一次票",
    plain: "金流商常常會重送同一筆付款通知，但你的票只會發一次。",
    how: "每個付款事件的 ID 都寫進一張有 UNIQUE 約束的表；第二次寫不進去就知道是重複的。這個 Demo 的「模擬付款」按鈕走的是同一段程式。",
    code: "INSERT INTO payment_events (external_event_id, …)\nON CONFLICT DO NOTHING",
  },
];

export function HowItWorks({ compact = false }: { compact?: boolean }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {items.map((it) => (
        <Card key={it.title} className="flex flex-col gap-3">
          <div className="flex items-center gap-3">
            <span className="grid size-9 place-items-center rounded-lg bg-accent-soft text-lg">{it.icon}</span>
            <h3 className="font-semibold">{it.title}</h3>
          </div>
          <p className="text-sm">{it.plain}</p>
          {!compact && (
            <>
              <p className="text-sm text-muted">{it.how}</p>
              <pre className="mt-auto overflow-x-auto rounded-lg bg-surface-2 px-3 py-2 font-mono text-xs leading-relaxed text-muted">
                {it.code}
              </pre>
            </>
          )}
        </Card>
      ))}
    </div>
  );
}

/** AI 功能的花費護欄（運作原理頁與活動頁的「背後怎麼做到的」共用） */
export function AiGuardrails() {
  return (
    <Card className="space-y-3 text-sm">
      <h2 className="text-lg font-semibold">🤖 AI 功能的花費護欄</h2>
      <p className="text-muted">
        活動頁的「智慧客服」會呼叫 Claude，每次都要花錢，所以在呼叫模型<strong className="text-ink">之前</strong>就會依序檢查：
      </p>
      <ol className="list-decimal space-y-1 pl-5 text-muted">
        <li>必須登入（未登入的請求連 AI 模組都進不去）</li>
        <li>Prompt Injection 偵測、個資（手機、Email）遮罩</li>
        <li>同一個人同時只能有一個 AI 請求；每分鐘、每天都有次數上限</li>
        <li>全站每日花費上限，用完當天就停用</li>
        <li>找不到相關政策內容時直接回覆「沒有資料」，完全不呼叫模型</li>
      </ol>
      <p className="text-muted">不想花錢？「常見問題」搜尋只做向量 + 關鍵字檢索，不會呼叫 LLM，可以無限使用。</p>
    </Card>
  );
}

/** README「量測數據」的本機壓測結果（只放實際量到的數字） */
export function LoadTestResults() {
  return (
    <Card className="space-y-3 text-sm">
      <h2 className="text-lg font-semibold">📊 實測：500 人同時搶 100 張票</h2>
      <p className="text-xs text-muted">本機量測（MacBook，API 單一程序、Postgres 在 Docker、壓測程式在同一台機器），不是線上環境的數字。</p>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[
          ["100", "人成功買到"],
          ["400", "人立刻收到「已售完」"],
          ["0", "張超賣"],
          ["0", "個伺服器錯誤"],
        ].map(([n, label]) => (
          <div key={label} className="rounded-lg bg-surface-2 px-3 py-2">
            <dt className="sr-only">{label}</dt>
            <dd className="font-mono text-2xl font-bold tabular-nums text-ink">{n}</dd>
            <dd className="text-xs text-muted">{label}</dd>
          </div>
        ))}
      </dl>
      <ul className="list-disc space-y-1 pl-5 text-muted">
        <li>吞吐量約 400 req/s，延遲 p50 約 0.8 秒、p95 約 1.2 秒。</li>
        <li>300 人各連點兩次（同一組 Idempotency-Key）搶 50 張：50 張訂單成立、50 次重放拿回同一張訂單、其餘收到已售完；約 490 req/s。</li>
        <li>「賣完就直接拒絕」的 fast-fail 檢查讓吞吐量提升約 19%（A/B 測試，各跑 3 次）。</li>
        <li>每次壓測後回資料庫驗證：成功訂單數 = 票數、剩餘庫存 = 0、0 個 5xx。</li>
      </ul>
    </Card>
  );
}
