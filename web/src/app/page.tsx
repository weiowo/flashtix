"use client";

import { useEffect, useState } from "react";
import { EventExperience } from "@/components/event/event-view";
import { FlashSaleSimulator } from "@/components/flash-sale-sim";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, friendlyMessage, type EventItem } from "@/lib/api";
import { useServer } from "@/lib/server-status";

/** 首頁就是購票頁：直接顯示開賣中的活動；有多個活動時用上方的標籤切換，不換頁。 */
export default function Home() {
  const { status } = useServer();
  const [events, setEvents] = useState<EventItem[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (status !== "ready") return;
    api<EventItem[]>("/api/v1/events", { auth: false })
      .then(setEvents)
      .catch((e) => setError(friendlyMessage(e)));
  }, [status]);

  const current = selected ?? events?.[0]?.id ?? null;

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <span className="inline-flex rounded-full bg-accent-soft px-3 py-1 text-xs font-medium text-accent">高併發搶票系統 · 互動 Demo</span>
        <p className="max-w-3xl text-4xl font-black leading-tight tracking-tight sm:text-6xl">
          一萬人同時按下購買，
          <br />
          <span className="text-neon">一張票也不會多賣。</span>
        </p>
        <p className="max-w-2xl text-muted">
          買票、付款、拿到 QR Code 電子票，全部在這一頁完成。過程中可以試試「模擬連續點擊」，看看系統怎麼處理同一筆購買被送出好幾次。
        </p>
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span className="rounded-md bg-surface-2 px-2 py-0.5 text-xs text-muted">本機實測</span>
          <span>
            500 人同時搶 100 張：<strong>100 人成功</strong>、400 人立刻收到已售完、<strong>0 張超賣</strong>、0 個伺服器錯誤。
          </span>
          <a href="#simulator" className="font-medium text-accent hover:underline">
            ⚡ 親自試試搶票模擬 ↓
          </a>
        </p>
      </section>
      <FlashSaleSimulator />
      {error && <Notice tone="bad">{error}</Notice>}
      {!events && !error && (
        <Card className="flex items-center gap-3 text-muted">
          <Spinner /> 正在準備活動資料⋯
        </Card>
      )}
      {events?.length === 0 && <Notice>目前沒有開賣中的活動，請稍後再回來看看。</Notice>}
      {events && events.length > 1 && (
        <div role="tablist" aria-label="開賣中的活動" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:px-0">
          {events.map((ev) => (
            <button
              key={ev.id}
              role="tab"
              type="button"
              aria-selected={ev.id === current}
              onClick={() => setSelected(ev.id)}
              className={`shrink-0 rounded-full border px-4 py-1.5 text-sm ${
                ev.id === current ? "border-accent bg-accent-soft font-medium text-accent" : "border-line text-muted hover:text-ink"
              }`}
            >
              {ev.title}
            </button>
          ))}
        </div>
      )}
      {current !== null && <EventExperience key={current} eventId={current} />}
    </div>
  );
}
