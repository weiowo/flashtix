"use client";

import { QRCodeSVG } from "qrcode.react";
import { Badge } from "@/components/ui";
import type { EventItem, Ticket } from "@/lib/api";
import { formatDate } from "@/lib/format";

/** 一張電子票：活動資訊 + QR Code。 */
export function TicketCard({
  ticket,
  event,
  ticketTypeName,
  orderId,
}: {
  ticket: Ticket;
  event?: EventItem;
  ticketTypeName?: string;
  orderId: number;
}) {
  const used = ticket.status !== "UNUSED";
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-surface">
      <div className="space-y-1 bg-accent px-5 py-4 text-accent-ink">
        <p className="text-xs opacity-80">{event ? formatDate(event.starts_at) : " "}</p>
        <p className="font-bold leading-tight">{event?.title ?? "活動票券"}</p>
      </div>
      <div className="relative space-y-4 border-t-2 border-dashed border-line p-5">
        <div className="flex items-center justify-between">
          <span className="font-semibold">{ticketTypeName ?? "票券"}</span>
          <Badge tone={used ? "neutral" : "ok"}>{ticket.status === "USED" ? "已使用" : ticket.status === "VOID" ? "已作廢" : "有效"}</Badge>
        </div>
        <div className={`mx-auto w-fit rounded-xl bg-white p-3 ${used ? "opacity-40" : ""}`}>
          <QRCodeSVG value={ticket.ticket_code} size={148} level="M" />
        </div>
        <p className="text-center font-mono text-sm tracking-widest">{ticket.ticket_code}</p>
        <p className="text-center text-xs text-muted">訂單 #{orderId}</p>
      </div>
    </div>
  );
}
