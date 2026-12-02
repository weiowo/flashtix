"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { AskBox } from "@/components/event/ask-box";
import { BuyPanel } from "@/components/event/buy-panel";
import { PolicySearch } from "@/components/event/policy-search";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, type EventItem, type TicketType } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useServer } from "@/lib/server-status";

const POLL_MS = 5000;

export function EventView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const eventId = Number(id);
  const { status } = useServer();
  const [event, setEvent] = useState<EventItem | null>(null);
  const [ticketTypes, setTicketTypes] = useState<TicketType[]>([]);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadStock = useCallback(() => {
    api<TicketType[]>(`/api/v1/events/${eventId}/ticket-types`, { auth: false }).then(
      (list) => {
        setTicketTypes(list);
        setUpdatedAt(new Date());
      },
      () => {}, // 輪詢失敗就等下一輪，不打擾使用者
    );
  }, [eventId]);

  useEffect(() => {
    if (status !== "ready") return;
    api<EventItem>(`/api/v1/events/${eventId}`, { auth: false })
      .then(setEvent)
      .catch((e: ApiError) => setError(e.status === 404 ? "找不到這個活動。" : e.message));
    loadStock();
    // 即時餘票：每 5 秒更新一次（分頁在背景時暫停，省流量）
    const t = setInterval(() => document.visibilityState === "visible" && loadStock(), POLL_MS);
    return () => clearInterval(t);
  }, [status, eventId, loadStock]);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!event)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 載入活動中⋯
      </Card>
    );

  return (
    <div className="space-y-6">
      <Link href="/" className="text-sm text-muted hover:text-ink">
        ← 所有活動
      </Link>
      <header className="space-y-2">
        <p className="text-sm text-muted">{formatDate(event.starts_at)}</p>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{event.title}</h1>
        {event.description && <p className="text-muted">{event.description}</p>}
        {updatedAt && (
          <p className="flex items-center gap-2 text-xs text-muted">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-ok opacity-60" />
              <span className="relative inline-flex size-2 rounded-full bg-ok" />
            </span>
            即時餘票 · 每 5 秒更新 · 最後更新 {updatedAt.toLocaleTimeString("zh-TW")}
          </p>
        )}
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <BuyPanel event={event} ticketTypes={ticketTypes} onChanged={loadStock} />
        <aside className="space-y-3 text-sm">
          <Card className="space-y-3">
            <h2 className="font-semibold">試試看</h2>
            <ul className="list-disc space-y-2 pl-5 text-muted">
              <li>
                按「<span className="text-ink">⚡ 模擬連點 ×3</span>」：三個請求帶同一組 key 同時送出，只會成立一張訂單，其他兩個拿回同一張（200 + 重放）。
              </li>
              <li>下單後不付款，10 分鐘後票會自動回到庫存。</li>
              <li>付款完成後到「我的票券」看 QR Code。</li>
            </ul>
            <Link href="/how-it-works" className="inline-block text-accent hover:underline">
              背後怎麼做到的 →
            </Link>
          </Card>
        </aside>
      </div>

      {event.policy_text && (
        <div className="grid gap-6 lg:grid-cols-2">
          <PolicySearch eventId={event.id} />
          <AskBox eventId={event.id} />
        </div>
      )}
    </div>
  );
}
