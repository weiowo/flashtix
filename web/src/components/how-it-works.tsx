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
