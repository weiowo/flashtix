"use client";

import { useEffect, useState } from "react";
import { TicketCard } from "@/components/account/ticket-card";
import { Notice, Spinner } from "@/components/ui";
import { api, friendlyMessage, type EventItem, type Ticket, type TicketType } from "@/lib/api";

/** 付款完成後，直接在活動頁顯示這張訂單的電子票。 */
export function OrderTickets({ orderId, event, ticketTypes }: { orderId: number; event: EventItem; ticketTypes: TicketType[] }) {
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Ticket[]>(`/api/v1/orders/${orderId}/tickets`).then(setTickets, (e) => setError(friendlyMessage(e)));
  }, [orderId]);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!tickets)
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <Spinner /> 正在出票⋯
      </p>
    );
  return (
    <ul className="grid gap-4 sm:grid-cols-2">
      {tickets.map((t) => (
        <li key={t.ticket_code}>
          <TicketCard
            ticket={t}
            event={event}
            ticketTypeName={ticketTypes.find((tt) => tt.id === t.ticket_type_id)?.name}
            orderId={orderId}
          />
        </li>
      ))}
    </ul>
  );
}
