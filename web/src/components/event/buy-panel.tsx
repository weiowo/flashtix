"use client";

import { useState } from "react";
import { Countdown } from "@/components/countdown";
import { GuestButton } from "@/components/guest";
import { PayButton } from "@/components/pay-button";
import { Badge, Button, Card, Notice, Spinner } from "@/components/ui";
import { apiRaw, ApiError, friendlyMessage, type EventItem, type Order, type TicketType } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useEngineerMode } from "@/lib/engineer-mode";
import { useUI } from "@/lib/ui";
import { OrderTickets } from "./order-tickets";
import { formatPrice, newIdempotencyKey } from "@/lib/format";
import { StockBar, TicketTypeName } from "./ticket-types";
import { BuyTip, PayTip, TicketTip } from "./tips";

type Attempt = {
  n: number;
  status: number | "…";
  replayed: boolean;
  orderId?: number;
  error?: string;
  ms?: number;
};

/** 工程師模式的請求紀錄用：保留技術細節 */
function explain(e: ApiError): string {
  if (e.message.includes("max_per_user")) return "超過每人限購數量（已付款與待付款的訂單都會算進去）";
  if (e.message.includes("sold out")) return "已售完，被別人搶先一步了";
  if (e.message.includes("not on sale")) return "目前不在販售時間";
  if (e.message.includes("different payload")) return "同一個 Idempotency-Key 不能拿來買不同的東西";
  return e.message;
}

/** 一般使用者看到的錯誤訊息 */
function userExplain(e: ApiError): string {
  if (e.message.includes("max_per_user")) return "超過每人限購數量（已付款和待付款的訂單都會計入）";
  if (e.message.includes("sold out")) return "很抱歉，票券已售完";
  if (e.message.includes("not on sale")) return "目前不在販售時間";
  if (e.message.includes("different payload")) return "購買內容有變動，請重新按一次購買";
  return friendlyMessage(e);
}

export function BuyPanel({
  event,
  ticketTypes,
  onChanged,
}: {
  event: EventItem;
  ticketTypes: TicketType[];
  onChanged: () => void;
}) {
  const { user } = useAuth();
  const engineer = useEngineerMode();
  const { openAuth, openDrawer } = useUI();
  const [qty, setQty] = useState<Record<number, number>>({});
  // 一次「購買嘗試」對應一個 key：按下購買時產生，重試沿用；改了選購內容才換新的
  const [key, setKey] = useState<string | null>(null);
  const [attempts, setAttempts] = useState<Attempt[]>([]);
  const [busy, setBusy] = useState(false);
  const [order, setOrder] = useState<Order | null>(null);
  const [paid, setPaid] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const items = Object.entries(qty)
    .filter(([, q]) => q > 0)
    .map(([id, q]) => ({ ticket_type_id: Number(id), quantity: q }));
  const total = items.reduce((sum, i) => {
    const tt = ticketTypes.find((t) => t.id === i.ticket_type_id);
    return sum + (tt ? Number(tt.price) * i.quantity : 0);
  }, 0);

  function changeQty(id: number, delta: number, max: number) {
    setQty((q) => ({ ...q, [id]: Math.max(0, Math.min(max, (q[id] ?? 0) + delta)) }));
    // 內容變了 = 新的購買意圖 → 下次按購買時產生新 key
    setKey(null);
    setAttempts([]);
    setError(null);
    setOrder(null);
    setPaid(false);
  }

  async function buy(times: number) {
    const k = key ?? newIdempotencyKey();
    setKey(k);
    setBusy(true);
    setError(null);
    const base = attempts.length;
    setAttempts((a) => [...a, ...Array.from({ length: times }, (_, i) => ({ n: base + i + 1, status: "…" as const, replayed: false }))]);

    const one = async (i: number) => {
      const started = performance.now();
      try {
        const res = await apiRaw<Order>("/api/v1/orders", {
          method: "POST",
          body: { event_id: event.id, items },
          headers: { "Idempotency-Key": k },
        });
        const replayed = res.headers.get("Idempotent-Replayed") === "true";
        update(i, { status: res.status, replayed, orderId: res.data.id, ms: performance.now() - started });
        setOrder(res.data);
      } catch (err) {
        const e = err as ApiError;
        update(i, { status: e.status, error: explain(e), ms: performance.now() - started });
        setError(userExplain(e));
      }
    };
    const update = (i: number, patch: Partial<Attempt>) =>
      setAttempts((a) => a.map((row) => (row.n === base + i + 1 ? { ...row, ...patch } : row)));

    await Promise.all(Array.from({ length: times }, (_, i) => one(i)));
    setBusy(false);
    onChanged();
  }

  function reset() {
    setQty({});
    setKey(null);
    setAttempts([]);
    setOrder(null);
    setPaid(false);
    setError(null);
  }

  return (
    <Card className="space-y-5">
      <div className="flex items-center gap-2">
        <h2 className="text-lg font-semibold">選擇票種</h2>
        <BuyTip />
      </div>
      <ul className="divide-y divide-line">
        {ticketTypes.map((tt) => {
          const q = qty[tt.id] ?? 0;
          const max = Math.min(tt.max_per_user, tt.available_quantity);
          return (
            <li key={tt.id} className="flex flex-wrap items-center gap-4 py-4 first:pt-0">
              <div className="min-w-48 flex-1 space-y-2">
                <TicketTypeName tt={tt} />
                <StockBar tt={tt} />
              </div>
              <div className="flex items-center gap-2" aria-label={`${tt.name} 數量`}>
                <Button variant="secondary" className="size-9 !p-0" onClick={() => changeQty(tt.id, -1, max)} disabled={q === 0 || !!order}>
                  −
                </Button>
                <span className="w-6 text-center font-mono tabular-nums">{q}</span>
                <Button variant="secondary" className="size-9 !p-0" onClick={() => changeQty(tt.id, 1, max)} disabled={q >= max || !!order}>
                  +
                </Button>
              </div>
            </li>
          );
        })}
      </ul>

      {engineer && (
        <div className="space-y-2 rounded-xl border border-dashed border-line bg-surface-2/60 p-4">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <span className="font-medium text-ink">Idempotency-Key</span>
            <Badge tone="accent">每次購買嘗試一組</Badge>
          </div>
          <code className="block break-all font-mono text-sm">{key ?? "（按下購買時才產生）"}</code>
          <p className="text-xs text-muted">
            重試或連點都帶同一組 key，後端只會建立一張訂單。改了票種或數量才會換一組新的。
          </p>
        </div>
      )}

      {!user ? (
        <div className="space-y-3">
          <GuestButton />
          <Button variant="secondary" onClick={openAuth} className="w-full">
            用 Email 登入 / 註冊
          </Button>
        </div>
      ) : order ? null : (
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => buy(1)} disabled={busy || items.length === 0} className="flex-1 py-3 text-base">
            {busy && <Spinner />}
            購買 {items.length > 0 && `· ${formatPrice(total)}`}
          </Button>
          {engineer && (
            <Button variant="secondary" onClick={() => buy(3)} disabled={busy || items.length === 0} title="同時送出 3 個相同 key 的請求">
              ⚡ 模擬連點 ×3
            </Button>
          )}
        </div>
      )}

      {engineer && attempts.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-medium">送出的請求</h3>
          <ol className="space-y-1 font-mono text-xs">
            {attempts.map((a) => (
              <li key={a.n} className="flex flex-wrap items-center gap-2 rounded-md bg-surface-2 px-3 py-2">
                <span className="text-muted">#{a.n}</span>
                <span>POST /orders</span>
                <span className={a.status === 201 ? "text-ok" : a.status === 200 ? "text-info" : a.status === "…" ? "text-muted" : "text-bad"}>
                  {a.status === "…" ? "…" : a.status}
                </span>
                {a.status === 201 && <span className="text-ok">建立新訂單 #{a.orderId}</span>}
                {a.replayed && <span className="text-info">重放 → 同一張訂單 #{a.orderId}（沒有再扣庫存）</span>}
                {a.error && <span className="text-bad">{a.error}</span>}
                {a.ms !== undefined && <span className="ml-auto text-muted">{Math.round(a.ms)} ms</span>}
              </li>
            ))}
          </ol>
        </div>
      )}

      {error && !order && <Notice tone="bad">{error}</Notice>}

      {order && (
        <div className={`space-y-3 rounded-xl p-4 ${paid ? "bg-ok-soft" : "bg-warn-soft"}`}>
          {paid ? (
            <>
              <div className="flex items-center gap-2">
                <p className="font-medium text-ok">🎉 付款完成，這是你的電子票！</p>
                <TicketTip />
              </div>
              <p className="text-sm text-muted">入場時出示 QR Code 即可，之後也能在「我的票券」找到。</p>
              <OrderTickets orderId={order.id} event={event} ticketTypes={ticketTypes} />
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => openDrawer("tickets")}>
                  我的票券
                </Button>
                <Button variant="ghost" onClick={reset}>
                  再買一次
                </Button>
              </div>
            </>
          ) : (
            <>
              <div className="flex items-start gap-2">
                <p className="text-sm">
                  <span className="font-medium">訂單 #{order.id} 已為你保留 {formatPrice(order.total_amount)}</span>
                  ，請在 <Countdown to={order.expires_at} /> 內付款，逾時票券會釋出給其他人。
                </p>
                <PayTip />
              </div>
              <div className="flex flex-wrap items-start gap-3">
                <PayButton
                  orderId={order.id}
                  onPaid={(o) => {
                    setOrder(o);
                    setPaid(true);
                  }}
                />
                <button type="button" onClick={() => openDrawer("orders")} className="py-2 text-sm text-muted hover:text-ink">
                  稍後再付（我的訂單）→
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </Card>
  );
}
