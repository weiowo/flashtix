"use client";

import { useState } from "react";
import { Badge, Button, ButtonLink, Card, Notice, Spinner } from "@/components/ui";
import { api, ApiError, type Source } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { SourceList } from "./policy-search";

type AskOut = { answer: string; sources: Source[]; model: string | null; used_llm: boolean };

export function AskBox({ eventId }: { eventId: number }) {
  const { user } = useAuth();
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
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="space-y-4 border-info/40">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">AI 問答</h2>
        <Badge tone="info">選用 · 會呼叫 Claude</Badge>
        <Badge>需登入 · 每人每天有次數上限</Badge>
      </div>
      <p className="text-sm text-muted">
        先用上面的檢索找出相關政策，再交給 Claude 根據這些段落回答並附上來源。API 額度有限，全站每天也有花費上限，用完就明天再來。
      </p>
      {!user ? (
        <ButtonLink href={`/login?next=/events/${eventId}`} variant="secondary">
          登入後使用 AI 問答
        </ButtonLink>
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
            {busy && <Spinner />} 問 AI
          </Button>
        </form>
      )}
      {error && <Notice tone="bad">{error}</Notice>}
      {res && (
        <div className="space-y-3">
          <div className="rounded-lg bg-info-soft p-4 text-sm whitespace-pre-line">{res.answer}</div>
          <p className="font-mono text-xs text-muted">
            {res.used_llm ? `model: ${res.model}` : "沒有找到相關政策 → 沒有呼叫模型（不花錢）"}
          </p>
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
