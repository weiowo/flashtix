"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Countdown, useNow } from "@/components/countdown";
import { OrderStatusBadge } from "@/components/order-status";
import { PayButton } from "@/components/pay-button";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, friendlyMessage, type Order } from "@/lib/api";
import { loadCatalog, type Catalog } from "@/lib/catalog";
import { formatDate, formatPrice } from "@/lib/format";
import { useUI } from "@/lib/ui";

export function OrderList() {
  const { openDrawer, closeDrawer } = useUI();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [catalog, setCatalog] = useState<Catalog>({ events: {}, ticketTypes: {} });
  const [error, setError] = useState<string | null>(null);
  const now = useNow();

  const load = useCallback(() => {
    api<Order[]>("/api/v1/orders")
      .then(async (list) => {
        setOrders(list);
        setCatalog(await loadCatalog(list.map((o) => o.event_id)));
      })
      .catch((e) => setError(friendlyMessage(e)));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // 有逾時但還是待付款的訂單：等系統釋放後自動刷新
  const onExpire = useCallback(() => {
    const t = setTimeout(load, 35_000);
    return () => clearTimeout(t);
  }, [load]);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!orders)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 載入訂單中⋯
      </Card>
    );
  if (orders.length === 0)
    return (
      <Card className="space-y-2 text-center">
        <p className="text-muted">還沒有任何訂單。</p>
        <p className="text-sm text-muted">選好票種、按下購買，訂單就會出現在這裡。</p>
      </Card>
    );

  return (
    <ul className="space-y-4">
      {orders.map((o) => (
        <li key={o.id}>
          <Card className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-sm text-muted">#{o.id}</span>
                  <OrderStatusBadge status={o.status} />
                </div>
                <Link href={`/events/${o.event_id}`} onClick={closeDrawer} className="block font-semibold hover:text-accent">
                  {catalog.events[o.event_id]?.title ?? "活動"}
                </Link>
                <p className="text-xs text-muted">下單時間 {formatDate(o.created_at)}</p>
              </div>
              <div className="text-right">
                <p className="text-lg font-semibold">{formatPrice(o.total_amount)}</p>
                {o.status === "PENDING" && (
                  <p className="text-sm text-muted">
                    剩餘付款時間 <Countdown to={o.expires_at} onExpire={onExpire} />
                  </p>
                )}
              </div>
            </div>
            <ul className="flex flex-wrap gap-2 text-sm">
              {o.items.map((it) => (
                <li key={it.ticket_type_id} className="rounded-md bg-surface-2 px-2.5 py-1">
                  {catalog.ticketTypes[it.ticket_type_id]?.name ?? "票券"} × {it.quantity}
                </li>
              ))}
            </ul>
            {o.status === "PENDING" && new Date(o.expires_at).getTime() > now && (
              <PayButton orderId={o.id} onPaid={() => load()} />
            )}
            {o.status === "PAID" && (
              <button type="button" onClick={() => openDrawer("tickets")} className="text-sm text-accent hover:underline">
                查看票券 →
              </button>
            )}
          </Card>
        </li>
      ))}
    </ul>
  );
}
