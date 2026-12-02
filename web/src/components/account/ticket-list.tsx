"use client";

import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { api, friendlyMessage, type Order, type Ticket } from "@/lib/api";
import { loadCatalog, type Catalog } from "@/lib/catalog";
import { useUI } from "@/lib/ui";
import { TicketCard } from "./ticket-card";

type Row = Ticket & { orderId: number; eventId: number };

/** 所有已付款訂單的票券。`narrow`：放在側邊抽屜裡時一欄排列。 */
export function TicketList({ narrow = false }: { narrow?: boolean }) {
  const { openDrawer } = useUI();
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
        setError(friendlyMessage(e));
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
        <Button variant="secondary" onClick={() => openDrawer("orders")}>
          查看我的訂單
        </Button>
      </Card>
    );

  return (
    <ul className={narrow ? "grid gap-4" : "grid gap-4 sm:grid-cols-2 lg:grid-cols-3"}>
      {rows.map((t) => (
        <li key={t.ticket_code}>
          <TicketCard
            ticket={t}
            event={catalog.events[t.eventId]}
            ticketTypeName={catalog.ticketTypes[t.ticket_type_id]?.name}
            orderId={t.orderId}
          />
        </li>
      ))}
    </ul>
  );
}
