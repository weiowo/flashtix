// 各功能旁的「實作細節」說明。技術名詞、花費、主機等內容只放在這裡和頁面底部的「背後怎麼做到的？」。
// 壓測數字只用 README「量測數據」裡實際量到的值，並註明是本機量測。

import { InfoTip, TipCode } from "@/components/info-tip";

export function StockTip() {
  return (
    <InfoTip title="即時餘票 · 不超賣">
      <p>100 人同時搶最後 1 張票，只會有 1 人搶到。前端每 5 秒更新一次餘票（分頁在背景時暫停），真正防超賣的是後端扣庫存的那一句 SQL：</p>
      <TipCode>{"UPDATE ticket_types\nSET available = available - :qty\nWHERE id = :id AND available >= :qty"}</TipCode>
      <p>資料庫保證這個條件式更新一次只有一個交易成功；沒搶到的人立刻收到「已售完」，不用排隊。賣完後先用不加鎖的讀取直接拒絕（fast-fail），A/B 測試吞吐量提升約 19%。</p>
      <p>本機實測：500 人同時搶 100 張 → 100 人成功、400 人收到已售完、0 張超賣、0 個伺服器錯誤（約 400 req/s，p95 約 1.2 秒）。</p>
    </InfoTip>
  );
}

export function BuyTip({ idemKey }: { idemKey: string | null }) {
  return (
    <InfoTip title="下單 · Idempotency-Key">
      <p>按下購買時前端產生一組 UUID 當 Idempotency-Key 送出；網路重試或連點都帶同一組，改了票種或數量才換新的。</p>
      <div className="space-y-1">
        <p className="font-medium text-ink">這次購買的 key</p>
        <TipCode>{idemKey ?? "（按下購買時才產生）"}</TipCode>
      </div>
      <TipCode>{"POST /api/v1/orders\nIdempotency-Key: 3f1c…\n→ 第 1 次：201 建立訂單\n→ 之後：200 + Idempotent-Replayed: true"}</TipCode>
      <p>後端看到用過的 key 就直接回傳原本那張訂單，不會再扣庫存。</p>
      <p>本機實測：300 人各連點兩次搶 50 張 → 50 張訂單成立、50 次重放拿回同一張訂單，沒有重複扣庫存（約 490 req/s）。</p>
    </InfoTip>
  );
}

export function CountdownTip() {
  return (
    <InfoTip title="保留 10 分鐘 · 逾時釋出">
      <p>訂單建立時是 PENDING，expires_at = 現在 + 10 分鐘。背景排程每 30 秒掃一次逾時訂單，標成 EXPIRED 並把庫存加回去：</p>
      <TipCode>{"SELECT … WHERE status = 'PENDING'\n  AND expires_at < now()\nFOR UPDATE SKIP LOCKED"}</TipCode>
      <p>正在付款的訂單被鎖住時排程會跳過（SKIP LOCKED），所以不會「付了錢卻被釋放」。</p>
    </InfoTip>
  );
}

export function PayTip() {
  return (
    <InfoTip title="示範付款 · 只發一次票">
      <p>「確認付款（示範）」走的是和金流 webhook 同一段處理程式，只是不會真的扣款。</p>
      <p>金流商常會重送同一筆付款通知：每個付款事件 ID 寫進有 UNIQUE 約束的表，重送的通知寫不進去，所以票只會發一次。</p>
      <TipCode>{"INSERT INTO payment_events (external_event_id, …)\nON CONFLICT DO NOTHING"}</TipCode>
    </InfoTip>
  );
}

export function TicketTip() {
  return (
    <InfoTip title="電子票 · 一次核銷">
      <p>付款成功時每張票產生一組隨機 ticket_code（16 個十六進位字元），QR Code 內容就是這組代碼。</p>
      <p>入場核銷用條件式原子更新，兩台掃描器同時掃同一張票也只有一台會成功：</p>
      <TipCode>{"UPDATE tickets SET status = 'USED'\nWHERE ticket_code = :code AND status = 'UNUSED'\nRETURNING used_at"}</TipCode>
    </InfoTip>
  );
}

export type ScoredSource = { index: number; score: number; vector_score: number; keyword_score: number };

export function SearchTip({ last }: { last?: ScoredSource[] | null }) {
  return (
    <InfoTip title="混合檢索 · 不呼叫 LLM">
      <p>活動政策切成段落後做 embedding 存進 pgvector。搜尋時把向量相似度和關鍵字分數加權合併，回傳最相關的 3 段。</p>
      <p>整個流程不呼叫 LLM，所以不花錢、可以無限使用。</p>
      {last && last.length > 0 && (
        <div className="space-y-1">
          <p className="font-medium text-ink">上一次搜尋的分數</p>
          <TipCode>
            {last.map((s) => `[${s.index}] 相關度 ${s.score.toFixed(3)} · 向量 ${s.vector_score.toFixed(2)} · 關鍵字 ${s.keyword_score.toFixed(2)}`).join("\n")}
          </TipCode>
        </div>
      )}
    </InfoTip>
  );
}

export function AskTip({ last }: { last?: { used_llm: boolean; model: string | null } | null }) {
  return (
    <InfoTip title="智慧客服 · RAG + 花費護欄">
      <p>先用同一套混合檢索找出相關政策段落，再交給 Claude 只根據這些段落回答並標註來源。</p>
      <p>呼叫模型之前會依序檢查：必須登入 → Prompt Injection 偵測、個資遮罩 → 每人同時一個請求、每分鐘 / 每天次數上限 → 全站每日花費上限。額度用完時畫面只顯示「目前提問人數較多」。</p>
      <p>找不到相關段落就直接回覆，完全不呼叫模型（不花錢）。</p>
      {last && <TipCode>{last.used_llm ? `上一次回答：model ${last.model}` : "上一次回答：沒找到相關政策 → 沒有呼叫模型"}</TipCode>}
    </InfoTip>
  );
}

export function GuestTip() {
  return (
    <InfoTip title="一鍵試玩 · 專屬訪客帳號">
      <p>在瀏覽器產生隨機 Email 與強密碼（約 144 bits），透過公開的註冊 API 建立帳號再登入，存在這個瀏覽器的 localStorage，下次回來還是同一個帳號。</p>
      <p>為什麼不用共用的 demo 帳號？大家會看到彼此的訂單，也會共用每人每天的 AI 次數。註冊 API 有每個 IP 每小時的次數限制，防止被濫用。</p>
      <p>伺服器還在啟動時也能先按：醒來後自動完成註冊與登入。</p>
    </InfoTip>
  );
}

export function WakeTip() {
  return (
    <InfoTip title="為什麼第一次要等一下">
      <p>後端架在 Render 免費方案，閒置一陣子會休眠，第一次連線大約要等 30–60 秒，醒來之後就很快了。</p>
      <p>前端會持續偵測伺服器狀態，醒來後自動載入，不用重新整理。</p>
    </InfoTip>
  );
}
