"use client";

import { useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, friendlyMessage, type Source } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useUI } from "@/lib/ui";
import { SourceList } from "./policy-search";
import { AskTip } from "./tips";

type AskOut = { answer: string; sources: Source[]; model: string | null; used_llm: boolean };

export function AskBox({ eventId }: { eventId: number }) {
  const { user } = useAuth();
  const { openAuth } = useUI();
  const [question, setQuestion] = useState("");
  const [res, setRes] = useState<AskOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setRes(null);
    try {
      setRes(
        await api<AskOut>(`/api/v1/events/${eventId}/ask`, { method: "POST", body: { question } }),
      );
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      // 一般使用者不談額度 / 花費：次數上限或服務暫停一律給中性的訊息
      setError(
        status === 429 || status === 503 ? "目前提問人數較多，請稍後再試。" : friendlyMessage(err),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="space-y-4 border-info/40">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">智慧客服</h2>
        <AskTip last={res} />
      </div>
      <p className="text-sm text-muted">
        用一句話描述你的問題，客服會依照本活動的購票須知回答並附上出處。{user ? "" : "登入後即可使用。"}
      </p>
      {!user ? (
        <Button variant="secondary" onClick={openAuth}>
          登入後開始提問
        </Button>
      ) : (
        <form onSubmit={ask} className="space-y-3">
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={500}
            rows={2}
            placeholder="例如：活動前三天還能退票嗎？"
            className="w-full resize-none rounded-lg border border-line bg-surface px-3 py-2 text-sm focus:border-accent focus:outline-none"
          />
          <Button type="submit" disabled={busy || !question.trim()}>
            {busy && <Spinner />} 送出問題
          </Button>
        </form>
      )}
      {error && <Notice tone="bad">{error}</Notice>}
      {res && (
        <div className="space-y-3">
          <div className="rounded-lg bg-info-soft p-4 text-sm whitespace-pre-line">{res.answer}</div>
          {res.sources.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer text-muted">參考來源（{res.sources.length}）</summary>
              <div className="mt-2">
                <SourceList sources={res.sources} />
              </div>
            </details>
          )}
        </div>
      )}
    </Card>
  );
}
