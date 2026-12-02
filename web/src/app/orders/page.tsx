"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Countdown, useNow } from "@/components/countdown";
import { OrderStatusBadge } from "@/components/order-status";
import { PayButton } from "@/components/pay-button";
import { RequireLogin } from "@/components/require-login";
import { ButtonLink, Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, type Order } from "@/lib/api";
import { loadCatalog, type Catalog } from "@/lib/catalog";
import { formatDate, formatPrice } from "@/lib/format";

export default function OrdersPage() {
  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold">我的訂單</h1>
        <p className="text-sm text-muted">待付款的訂單會保留 10 分鐘；逾時後系統排程會在 30 秒內把票放回庫存。</p>
      </header>
      <RequireLogin next="/orders">
        <OrderList />
      </RequireLogin>
    </div>
  );
}

function OrderList() {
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
      .catch((e: ApiError) => setError(e.message));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // 有逾時但還是 PENDING 的訂單：等排程釋放後自動刷新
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
      <Card className="space-y-4 text-center">
        <p className="text-muted">還沒有任何訂單。</p>
        <ButtonLink href="/">去搶票</ButtonLink>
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
                <Link href={`/events/${o.event_id}`} className="block font-semibold hover:text-accent">
                  {catalog.events[o.event_id]?.title ?? `活動 #${o.event_id}`}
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
                  {catalog.ticketTypes[it.ticket_type_id]?.name ?? `票種 #${it.ticket_type_id}`} × {it.quantity}
                </li>
              ))}
            </ul>
            {o.status === "PENDING" && new Date(o.expires_at).getTime() > now && (
              <PayButton orderId={o.id} onPaid={() => load()} />
            )}
            {o.status === "PAID" && (
              <Link href="/tickets" className="inline-block text-sm text-accent hover:underline">
                查看票券 →
              </Link>
            )}
          </Card>
        </li>
      ))}
    </ul>
  );
}
