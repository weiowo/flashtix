"use client";

import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";
import { RequireLogin } from "@/components/require-login";
import { Badge, ButtonLink, Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, type Order, type Ticket } from "@/lib/api";
import { loadCatalog, type Catalog } from "@/lib/catalog";
import { formatDate } from "@/lib/format";

type Row = Ticket & { orderId: number; eventId: number };

export default function TicketsPage() {
  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold">我的票券</h1>
        <p className="text-sm text-muted">入場時出示 QR Code，工作人員掃描後票券就會標記為已使用（一票只能進場一次）。</p>
      </header>
      <RequireLogin next="/tickets">
        <TicketGrid />
      </RequireLogin>
    </div>
  );
}

function TicketGrid() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [catalog, setCatalog] = useState<Catalog>({ events: {}, ticketTypes: {} });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const orders = (await api<Order[]>("/api/v1/orders")).filter((o) => o.status === "PAID");
        const perOrder = await Promise.all(
          orders.map(async (o) =>
            (await api<Ticket[]>(`/api/v1/orders/${o.id}/tickets`)).map((t) => ({ ...t, orderId: o.id, eventId: o.event_id })),
          ),
        );
        setRows(perOrder.flat());
        setCatalog(await loadCatalog(orders.map((o) => o.event_id)));
      } catch (e) {
        setError((e as ApiError).message);
      }
    })();
  }, []);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!rows)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 載入票券中⋯
      </Card>
    );
  if (rows.length === 0)
    return (
      <Card className="space-y-4 text-center">
        <p className="text-muted">還沒有票券。付款完成後票券會出現在這裡。</p>
        <ButtonLink href="/orders">查看我的訂單</ButtonLink>
      </Card>
    );

  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {rows.map((t) => {
        const ev = catalog.events[t.eventId];
        const used = t.status !== "UNUSED";
        return (
          <li key={t.ticket_code} className="overflow-hidden rounded-2xl border border-line bg-surface">
            <div className="space-y-1 bg-accent px-5 py-4 text-accent-ink">
              <p className="text-xs opacity-80">{ev ? formatDate(ev.starts_at) : " "}</p>
              <p className="font-bold leading-tight">{ev?.title ?? `活動 #${t.eventId}`}</p>
            </div>
            <div className="relative space-y-4 border-t-2 border-dashed border-line p-5">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{catalog.ticketTypes[t.ticket_type_id]?.name ?? `票種 #${t.ticket_type_id}`}</span>
                <Badge tone={used ? "neutral" : "ok"}>{t.status === "USED" ? "已使用" : t.status === "VOID" ? "已作廢" : "有效"}</Badge>
              </div>
              <div className={`mx-auto w-fit rounded-xl bg-white p-3 ${used ? "opacity-40" : ""}`}>
                <QRCodeSVG value={t.ticket_code} size={148} level="M" />
              </div>
              <p className="text-center font-mono text-sm tracking-widest">{t.ticket_code}</p>
              <p className="text-center text-xs text-muted">訂單 #{t.orderId}</p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
