"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { HowItWorks } from "@/components/how-it-works";
import { Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, type EventItem } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useServer } from "@/lib/server-status";

export default function Home() {
  const { status } = useServer();
  const [events, setEvents] = useState<EventItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (status !== "ready") return;
    api<EventItem[]>("/api/v1/events", { auth: false })
      .then(setEvents)
      .catch((e: ApiError) => setError(e.message));
  }, [status]);

  return (
    <div className="space-y-12">
      <section className="space-y-4 pt-4">
        <span className="inline-flex rounded-full bg-accent-soft px-3 py-1 text-xs font-medium text-accent">
          高併發搶票系統 · 互動 Demo
        </span>
        <h1 className="max-w-3xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
          一萬人同時按下購買，
          <br />
          <span className="text-accent">一張票也不會多賣。</span>
        </h1>
        <p className="max-w-2xl text-muted">
          註冊一個帳號、買票、模擬付款、拿到 QR Code 電子票。過程中你可以試著狂按購買鍵，看看系統怎麼處理。
        </p>
      </section>

      <section className="space-y-4">
        <h2 className="text-xl font-semibold">開賣中的活動</h2>
        {error && <Notice tone="bad">{error}</Notice>}
        {!events && !error && (
          <Card className="flex items-center gap-3 text-muted">
            <Spinner /> 載入活動中⋯
          </Card>
        )}
        {events?.length === 0 && <Notice>目前沒有開賣中的活動。</Notice>}
        <div className="grid gap-4">
          {events?.map((ev) => (
            <Link
              key={ev.id}
              href={`/events/${ev.id}`}
              className="group block rounded-2xl border border-line bg-surface p-6 transition hover:border-accent"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1">
                  <p className="text-sm text-muted">{formatDate(ev.starts_at)}</p>
                  <h3 className="text-2xl font-bold tracking-tight">{ev.title}</h3>
                  {ev.description && <p className="text-muted">{ev.description}</p>}
                </div>
                <span className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-accent-ink transition group-hover:brightness-110">
                  立即搶票 →
                </span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex items-end justify-between gap-4">
          <h2 className="text-xl font-semibold">它是怎麼做到的？</h2>
          <Link href="/how-it-works" className="text-sm text-accent hover:underline">
            看詳細說明 →
          </Link>
        </div>
        <HowItWorks compact />
      </section>
    </div>
  );
}
