"use client";

import { useEffect, useState } from "react";
import { EventExperience } from "@/components/event/event-view";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, friendlyMessage, type EventItem } from "@/lib/api";
import { useEngineerMode } from "@/lib/engineer-mode";
import { useServer } from "@/lib/server-status";

/** 首頁就是購票頁：直接顯示開賣中的活動；有多個活動時用上方的標籤切換，不換頁。 */
export default function Home() {
  const { status } = useServer();
  const engineer = useEngineerMode();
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
      {engineer && (
        <span className="inline-flex rounded-full bg-accent-soft px-3 py-1 text-xs font-medium text-accent">
          高併發搶票系統 · 互動 Demo
        </span>
      )}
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
