// 工程師模式的 ⓘ 技術說明。一般模式下 InfoTip 不會渲染任何東西。

import { InfoTip, TipCode } from "@/components/info-tip";

export function StockTip() {
  return (
    <InfoTip title="即時餘票 · 不超賣">
      <p>前端每 5 秒輪詢一次票種列表（分頁在背景時暫停）。真正防超賣的是後端扣庫存的那一句 SQL：</p>
      <TipCode>{"UPDATE ticket_types\nSET available = available - :qty\nWHERE id = :id AND available >= :qty"}</TipCode>
      <p>資料庫保證這個條件式更新一次只有一個交易成功；沒搶到的人立刻收到「已售完」，不用排隊。</p>
    </InfoTip>
  );
}

export function BuyTip() {
  return (
    <InfoTip title="下單 · Idempotency-Key">
      <p>按下購買時前端產生一組 UUID 當 Idempotency-Key 送出；網路重試或連點都帶同一組。</p>
      <TipCode>{"POST /api/v1/orders\nIdempotency-Key: 3f1c…\n→ 第 1 次：201 建立訂單\n→ 之後：200 + Idempotent-Replayed: true"}</TipCode>
      <p>後端看到用過的 key 就直接回傳原本那張訂單，不會再扣庫存。改了票種或數量才會換新的 key。用「⚡ 模擬連點 ×3」可以實際看到。</p>
    </InfoTip>
  );
}

export function PayTip() {
  return (
    <InfoTip title="保留 10 分鐘 · 模擬付款">
      <p>訂單建立時是 PENDING，expires_at = 現在 + 10 分鐘。背景排程每 30 秒掃一次逾時訂單、標成 EXPIRED 並把庫存加回去：</p>
      <TipCode>{"SELECT … WHERE status = 'PENDING'\n  AND expires_at < now()\nFOR UPDATE SKIP LOCKED"}</TipCode>
      <p>
        「確認付款（示範）」走的是和金流 webhook 同一段處理程式；每個付款事件 ID 寫進有 UNIQUE 約束的表，重送的通知寫不進去，所以票只會發一次。
      </p>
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

export function SearchTip() {
  return (
    <InfoTip title="混合檢索 · 不呼叫 LLM">
      <p>活動政策切成段落後做 embedding 存進 pgvector。搜尋時把向量相似度和關鍵字分數加權合併，回傳最相關的 3 段。</p>
      <p>整個流程不呼叫 LLM，所以免費、可以無限使用。工程師模式下每段結果會顯示相關度、向量與關鍵字分數。</p>
    </InfoTip>
  );
}

export function AskTip() {
  return (
    <InfoTip title="智慧客服 · RAG + 花費護欄">
      <p>先用同一套混合檢索找出相關政策段落，再交給 Claude 只根據這些段落回答並標註來源。</p>
      <p>呼叫模型之前會依序檢查：必須登入 → Prompt Injection 偵測、個資遮罩 → 每人同時一個請求、每分鐘 / 每天次數上限 → 全站每日花費上限。</p>
      <p>找不到相關段落就直接回覆，完全不呼叫模型（不花錢）。</p>
    </InfoTip>
  );
}
