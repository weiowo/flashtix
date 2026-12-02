"use client";

import { useState } from "react";
import { Badge, Button, Card, Input, Notice, Spinner } from "@/components/ui";
import { api, ApiError, friendlyMessage, type Source } from "@/lib/api";
import { useEngineerMode } from "@/lib/engineer-mode";
import { SearchTip } from "./tips";

const examples = ["可以退票嗎", "小孩可以入場嗎", "可以帶水嗎", "幾點開放入場"];

export function SourceList({ sources }: { sources: Source[] }) {
  const engineer = useEngineerMode();
  return (
    <ol className="space-y-2">
      {sources.map((s) => (
        <li key={s.chunk_id} className="rounded-lg bg-surface-2 p-3 text-sm">
          {engineer && (
            <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-xs text-muted">
              <span>[{s.index}]</span>
              <span>相關度 {s.score.toFixed(3)}</span>
              <span>向量 {s.vector_score.toFixed(2)}</span>
              <span>關鍵字 {s.keyword_score.toFixed(2)}</span>
            </div>
          )}
          <p className="whitespace-pre-line">{s.content}</p>
        </li>
      ))}
    </ol>
  );
}

export function PolicySearch({ eventId }: { eventId: number }) {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Source[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const engineer = useEngineerMode();

  async function search(query: string) {
    if (!query.trim()) return;
    setQ(query);
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ results: Source[] }>(
        `/api/v1/events/${eventId}/policy/search?q=${encodeURIComponent(query)}&top_k=3`,
        { auth: false },
      );
      setResults(res.results);
    } catch (err) {
      const e = err as ApiError;
      setError(e.status === 503 ? "搜尋功能暫時無法使用，請稍後再試。" : friendlyMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{engineer ? "政策搜尋" : "常見問題"}</h2>
        {engineer && <Badge tone="ok">免費 · 不呼叫 AI</Badge>}
        <SearchTip />
      </div>
      <p className="text-sm text-muted">
        {engineer
          ? "用語意向量 + 關鍵字混合檢索活動政策，找出最相關的段落。"
          : "搜尋購票須知：退票、入場、攜帶物品等規定，輸入關鍵字或點選下方常見問題。"}
      </p>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          search(q);
        }}
      >
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="例如：可以退票嗎" maxLength={200} />
        <Button type="submit" variant="secondary" className="shrink-0 whitespace-nowrap" disabled={busy || !q.trim()}>
          {busy ? <Spinner /> : "搜尋"}
        </Button>
      </form>
      <div className="flex flex-wrap gap-2">
        {examples.map((ex) => (
          <button key={ex} onClick={() => search(ex)} className="rounded-full border border-line px-3 py-1 text-xs text-muted hover:border-accent hover:text-ink">
            {ex}
          </button>
        ))}
      </div>
      {error && <Notice tone="bad">{error}</Notice>}
      {results && (results.length ? <SourceList sources={results} /> : <Notice>{engineer ? "找不到相關段落。" : "找不到相關說明，換個關鍵字試試看。"}</Notice>)}
    </Card>
  );
}
