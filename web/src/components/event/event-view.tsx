"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import { AskBox } from "@/components/event/ask-box";
import { BuyPanel } from "@/components/event/buy-panel";
import { PolicySearch } from "@/components/event/policy-search";
import { AiGuardrails, HowItWorks } from "@/components/how-it-works";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, friendlyMessage, type EventItem, type TicketType } from "@/lib/api";
import { useEngineerMode } from "@/lib/engineer-mode";
import { formatDate } from "@/lib/format";
import { useServer } from "@/lib/server-status";
import { StockTip } from "./tips";

const POLL_MS = 5000;

/** /events/[id]：直接開某個活動的網址 */
export function EventView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <EventExperience eventId={Number(id)} />;
}

/**
 * 單頁購票體驗：活動資訊 → 選票 → 購買 → 付款 → 電子票，全部在同一頁完成；
 * 登入、我的訂單 / 我的票券用視窗與抽屜打開，不離開這一頁。
 */
export function EventExperience({ eventId }: { eventId: number }) {
  const { status } = useServer();
  const engineer = useEngineerMode();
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
      .catch((e: ApiError) => setError(e.status === 404 ? "找不到這個活動。" : friendlyMessage(e)));
    loadStock();
    // 即時餘票：每 5 秒更新一次（分頁在背景時暫停，省流量）
    const t = setInterval(() => document.visibilityState === "visible" && loadStock(), POLL_MS);
    return () => clearInterval(t);
  }, [status, eventId, loadStock]);

  if (error) return <Notice tone="bad">{error}</Notice>;
  if (!event)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 正在準備活動資料⋯
      </Card>
    );

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <p className="text-sm text-muted">{formatDate(event.starts_at)}</p>
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{event.title}</h1>
        {event.description && <p className="text-muted">{event.description}</p>}
        {updatedAt && (
          <div className="flex items-center gap-2 text-xs text-muted">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-ok opacity-60" />
              <span className="relative inline-flex size-2 rounded-full bg-ok" />
            </span>
            {engineer ? "即時餘票 · 每 5 秒更新" : "餘票即時更新"} · 最後更新 {updatedAt.toLocaleTimeString("zh-TW")}
            <StockTip />
          </div>
        )}
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <BuyPanel event={event} ticketTypes={ticketTypes} onChanged={loadStock} />
        <aside className="space-y-3 text-sm">
          <Card className="space-y-3">
            <h2 className="font-semibold">購票須知</h2>
            <ul className="list-disc space-y-2 pl-5 text-muted">
              <li>下單後票券會為你保留 10 分鐘，請在時限內完成付款；逾時未付款，票券會釋出給其他人。</li>
              <li>每個票種都有每人限購張數，待付款的訂單也會計入。</li>
              <li>付款完成後，電子票會直接顯示在這裡，入場時出示 QR Code 即可。</li>
            </ul>
          </Card>
          {engineer && (
            <Card className="space-y-3">
              <h2 className="font-semibold">試試看</h2>
              <ul className="list-disc space-y-2 pl-5 text-muted">
                <li>
                  按「<span className="text-ink">⚡ 模擬連點 ×3</span>」：三個請求帶同一組 key 同時送出，只會成立一張訂單，其他兩個拿回同一張（200 + 重放）。
                </li>
                <li>下單後不付款，10 分鐘後票會自動回到庫存。</li>
                <li>付款完成後票券直接出現在購票區，「我的票券」也看得到。</li>
                <li>點各區塊旁的 ⓘ 看技術細節。</li>
              </ul>
              <a href="#how-it-works" className="inline-block text-accent hover:underline">
                背後怎麼做到的 ↓
              </a>
            </Card>
          )}
        </aside>
      </div>

      {event.policy_text && (
        <div className="grid gap-6 lg:grid-cols-2">
          <PolicySearch eventId={event.id} />
          <AskBox eventId={event.id} />
        </div>
      )}

      {engineer && (
        <details id="how-it-works" className="group rounded-2xl border border-line bg-surface-2/40">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-4 font-semibold sm:px-6">
            背後怎麼做到的？
            <span className="text-muted transition group-open:rotate-180">⌄</span>
          </summary>
          <div className="space-y-4 px-4 pb-5 sm:px-6">
            <p className="text-sm text-muted">
              熱門場次開賣的那一秒，成千上萬人同時按下購買。這幾個機制保證：不超賣、不重複扣款、沒付款的票會回來、付款通知重送也不會多發票。
            </p>
            <HowItWorks />
            <AiGuardrails />
            <Link href="/how-it-works" className="inline-block text-sm text-accent hover:underline">
              在獨立頁面閱讀 →
            </Link>
          </div>
        </details>
      )}
    </div>
  );
}
