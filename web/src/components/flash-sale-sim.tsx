"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { InfoTip, TipCode } from "./info-tip";
import { Button, Notice, Spinner } from "./ui";
import { api, friendlyMessage } from "@/lib/api";
import { useServer } from "@/lib/server-status";

type Outcome = "success" | "sold_out" | "replayed" | "error";
type Attempt = { buyer: number; outcome: Outcome; start_ms: number; end_ms: number };
type Result = {
  buyers: number;
  tickets: number;
  double_click: boolean;
  requests: number;
  duration_ms: number;
  counts: Record<Outcome, number>;
  orders_created: number;
  stock_left: number;
  max_orders_per_buyer: number;
  oversold: number;
  attempts: Attempt[];
};

const PRESETS = [
  { buyers: 100, tickets: 10, label: "100 人搶 10 張" },
  { buyers: 200, tickets: 20, label: "200 人搶 20 張" },
  { buyers: 300, tickets: 10, label: "300 人搶 10 張" },
];

const REPLAY_MS = 2600; // 不管實際花多久，都用約 2.6 秒重播，看得清楚

type Phase = "idle" | "sending" | "replaying" | "done";

/**
 * 搶票模擬器：伺服器上真的讓 N 個買家同時下單（真實交易、沙盒資料），
 * 前端拿到每個人的結果與「真實的完成時間」後，依時間順序重播。
 */
export function FlashSaleSimulator() {
  const { status } = useServer();
  const [preset, setPreset] = useState(PRESETS[1]);
  const [doubleClick, setDoubleClick] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<Result | null>(null);
  const [progress, setProgress] = useState(0); // 0~1：重播進度
  const [error, setError] = useState<string | null>(null);
  const raf = useRef<number | null>(null);

  const section = useRef<HTMLElement>(null);
  useEffect(() => () => void (raf.current && cancelAnimationFrame(raf.current)), []);

  // 從其他地方點「#simulator」連結進來時：模擬器要等活動資料載入後才出現，
  // 瀏覽器原生的錨點捲動會落空，所以出現時自己捲過來
  useEffect(() => {
    if (location.hash === "#simulator") section.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  async function start() {
    setError(null);
    setResult(null);
    setProgress(0);
    setPhase("sending");
    try {
      const r = await api<Result>("/api/v1/demo/flash-sale", {
        method: "POST",
        auth: false,
        body: { buyers: preset.buyers, tickets: preset.tickets, double_click: doubleClick },
      });
      setResult(r);
      replay();
    } catch (e) {
      setError(friendlyMessage(e));
      setPhase("idle");
    }
  }

  function replay() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setProgress(1);
      setPhase("done");
      return;
    }
    setPhase("replaying");
    const t0 = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - t0) / REPLAY_MS);
      setProgress(p);
      if (p < 1) raf.current = requestAnimationFrame(tick);
      else setPhase("done");
    };
    raf.current = requestAnimationFrame(tick);
  }

  // 目前重播到的時間點（以伺服器的真實毫秒計）
  const clock = result ? progress * result.duration_ms : 0;
  const shown = useMemo(() => {
    if (!result) return [];
    return result.attempts.filter((a) => a.end_ms <= clock);
  }, [result, clock]);

  // 每個買家坐在哪個位置：每一場重新洗牌。
  // 伺服器依序建立買家，越早建立的越容易搶到；不洗牌的話綠點會全擠在前兩排，看起來像排好的
  const buyers = preset.buyers;
  const seats = useMemo(() => shuffle(buyers, result?.duration_ms ?? 0), [buyers, result]);

  // 每個位置的狀態：有成功就是成功；連點的第二下被擋下來時加一圈藍框
  const dotState = useMemo(() => {
    const state: (Outcome | null)[] = Array(buyers).fill(null);
    const replayed = new Set<number>();
    for (const a of shown) {
      const seat = seats[a.buyer];
      if (a.outcome === "replayed") replayed.add(seat);
      else if (state[seat] !== "success") state[seat] = a.outcome;
    }
    return { state, replayed };
  }, [shown, buyers, seats]);

  const live = useMemo(() => {
    const c = { success: 0, sold_out: 0, replayed: 0, error: 0 };
    for (const a of shown) c[a.outcome] += 1;
    return c;
  }, [shown]);

  const tickets = result?.tickets ?? preset.tickets;
  const stock = Math.max(0, tickets - live.success);
  const busy = phase === "sending" || phase === "replaying";

  return (
    <section ref={section} id="simulator" className="neon-card scroll-mt-20 space-y-6 rounded-3xl p-5 sm:p-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <p className="inline-flex items-center gap-2 text-xs font-semibold tracking-widest text-accent uppercase">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-accent opacity-70" />
              <span className="relative inline-flex size-2 rounded-full bg-accent" />
            </span>
            Live 搶票模擬
          </p>
          <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">
            親眼看看：<span className="text-neon">{preset.buyers} 人同時搶 {preset.tickets} 張</span>
          </h2>
          <p className="max-w-xl text-sm text-muted">
            按下開搶，伺服器會真的讓 {preset.buyers} 位買家同時下單。每個點是一位買家：
            <span className="text-ok">綠色搶到</span>、灰色收到已售完
            {doubleClick && <>、<span className="text-info">藍框是連點的第二下被擋下</span></>}。
          </p>
        </div>
        <InfoTip title="這不是動畫造假">
          <p>
            每一位買家都走跟真實下單完全相同的程式：原子條件更新扣庫存、單一交易、冪等檢查，同時打到真的 PostgreSQL。
          </p>
          <p>為了不影響真實使用者：每次模擬建立臨時活動與帳號，跑完立刻刪除；同一時間只跑一場，最多佔用 20 條資料庫連線。</p>
          <p>畫面上的點依照伺服器回報的「真實完成時間」重播；最後的數字是重新查資料庫驗證的結果。</p>
          <TipCode>{"POST /api/v1/demo/flash-sale\n{ buyers: 200, tickets: 20 }"}</TipCode>
        </InfoTip>
      </header>

      <div className="flex flex-wrap items-center gap-3">
        <div role="radiogroup" aria-label="模擬規模" className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              role="radio"
              aria-checked={p === preset}
              disabled={busy}
              onClick={() => {
                setPreset(p);
                setResult(null);
                setPhase("idle");
              }}
              className={`rounded-full border px-3.5 py-1.5 text-sm transition disabled:opacity-50 ${
                p === preset ? "border-accent bg-accent-soft font-medium text-accent" : "border-line text-muted hover:text-ink"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-muted select-none">
          <input
            type="checkbox"
            checked={doubleClick}
            disabled={busy}
            onChange={(e) => setDoubleClick(e.target.checked)}
            className="size-4 accent-[var(--accent)]"
          />
          每個人都手滑連點兩下
        </label>
        <Button
          onClick={start}
          disabled={busy || status !== "ready"}
          className="ml-auto px-6 py-2.5 text-base shadow-[0_0_24px_-4px_var(--accent)]"
        >
          {phase === "sending" ? (
            <>
              <Spinner /> 送出中⋯
            </>
          ) : phase === "replaying" ? (
            "搶票中⋯"
          ) : phase === "done" ? (
            "⚡ 再搶一次"
          ) : (
            "⚡ 開搶"
          )}
        </Button>
      </div>

      {error && <Notice tone="bad">{error}</Notice>}

      <div className="grid gap-6 lg:grid-cols-[1fr_16rem]">
        <Arena state={dotState.state} replayed={dotState.replayed} waiting={phase === "sending"} />
        <div className="space-y-3">
          <StockMeter stock={stock} tickets={tickets} />
          <Stat label="搶到" value={live.success} tone="ok" />
          <Stat label="收到已售完" value={live.sold_out} tone="muted" />
          {(doubleClick || live.replayed > 0) && <Stat label="連點被擋下" value={live.replayed} tone="info" />}
          {(result?.double_click ?? doubleClick) && (
            <p className="px-1 text-xs text-muted">每人送出 2 次，上面的數字以「請求」計算</p>
          )}
        </div>
      </div>

      {phase === "done" && result && <Verdict result={result} />}
    </section>
  );
}

function Arena({
  state,
  replayed,
  waiting,
}: {
  state: (Outcome | null)[];
  replayed: Set<number>;
  waiting: boolean;
}) {
  return (
    <div
      aria-hidden
      className="grid content-center gap-2 rounded-2xl border border-line bg-bg/60 p-4 sm:p-5"
      style={{ gridTemplateColumns: "repeat(auto-fill, minmax(15px, 1fr))" }}
    >
      {state.map((s, i) => (
        <span
          key={i}
          className={`aspect-square rounded-full transition-colors duration-300 ${
            s === "success"
              ? "animate-pop bg-ok shadow-[0_0_10px_var(--ok)]"
              : s === "sold_out"
                ? "bg-muted/25"
                : s === "error"
                  ? "bg-bad"
                  : waiting
                    ? "animate-pulse bg-accent/50"
                    : "bg-line"
          } ${replayed.has(i) ? "ring-2 ring-info ring-offset-1 ring-offset-bg" : ""}`}
          style={waiting ? { animationDelay: `${(i % 17) * 60}ms` } : undefined}
        />
      ))}
    </div>
  );
}

function StockMeter({ stock, tickets }: { stock: number; tickets: number }) {
  const pct = tickets ? (stock / tickets) * 100 : 0;
  return (
    <div className="rounded-2xl border border-line bg-surface-2 p-4">
      <p className="text-xs text-muted">剩餘庫存</p>
      <p className={`font-mono text-4xl font-bold tabular-nums ${stock === 0 ? "text-bad" : "text-ink"}`}>
        {stock}
        <span className="text-base font-normal text-muted"> / {tickets}</span>
      </p>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-line">
        <div
          className="h-full rounded-full bg-gradient-to-r from-accent to-accent-2 transition-[width] duration-200"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone: "ok" | "muted" | "info" }) {
  const color = { ok: "text-ok", muted: "text-muted", info: "text-info" }[tone];
  return (
    <div className="flex items-baseline justify-between rounded-xl border border-line px-4 py-2.5">
      <span className="text-sm text-muted">{label}</span>
      <span className={`font-mono text-2xl font-semibold tabular-nums ${color}`}>{value}</span>
    </div>
  );
}

/** 0..n-1 的隨機排列（Fisher–Yates）；seed 一樣結果就一樣，重播過程中位置不會跳動 */
function shuffle(n: number, seed: number): number[] {
  const order = Array.from({ length: n }, (_, i) => i);
  let x = Math.floor(seed * 1000) % 2147483647 || 1;
  const rand = () => (x = (x * 48271) % 2147483647) / 2147483647;
  for (let i = n - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  return order;
}

function percentile(sorted: number[], p: number) {
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.floor((p / 100) * sorted.length))];
}

function Verdict({ result }: { result: Result }) {
  const latencies = result.attempts.map((a) => a.end_ms - a.start_ms).sort((a, b) => a - b);
  const p50 = percentile(latencies, 50);
  const p95 = percentile(latencies, 95);
  // 延遲分佈：切 12 格
  const max = latencies.at(-1) ?? 1;
  const bins = Array(12).fill(0);
  for (const l of latencies) bins[Math.min(11, Math.floor((l / max) * 12))] += 1;
  const peak = Math.max(...bins, 1);
  const ok = result.oversold === 0 && result.stock_left === 0 && result.max_orders_per_buyer <= 1;

  return (
    <div className="animate-rise grid gap-4 rounded-2xl border border-line bg-surface-2 p-5 md:grid-cols-[1fr_15rem]">
      <div className="space-y-3">
        <p className={`text-xl font-bold ${ok ? "text-ok" : "text-bad"}`}>
          {ok ? "✅ 0 張超賣" : `❌ 超賣 ${result.oversold} 張`}
        </p>
        <ul className="space-y-1.5 text-sm text-muted">
          <li>
            {result.requests} 個請求在 <strong className="text-ink">{Math.round(result.duration_ms)} ms</strong> 內處理完
          </li>
          <li>
            資料庫驗證：成功訂單 <strong className="text-ink">{result.orders_created}</strong> ＝ 票數{" "}
            <strong className="text-ink">{result.tickets}</strong>，剩餘庫存 <strong className="text-ink">{result.stock_left}</strong>
          </li>
          <li>
            每位買家最多 <strong className="text-ink">{result.max_orders_per_buyer}</strong> 筆訂單
            {result.double_click && "（連點兩下也一樣）"}
          </li>
          {result.counts.error > 0 && <li className="text-bad">錯誤 {result.counts.error} 次</li>}
        </ul>
      </div>
      <div>
        <p className="mb-2 text-xs text-muted">
          每個請求的處理時間 · p50 {Math.round(p50)} ms · p95 {Math.round(p95)} ms
        </p>
        <div className="flex h-20 items-end gap-1">
          {bins.map((n, i) => (
            <div
              key={i}
              className="flex-1 rounded-t bg-gradient-to-t from-accent-2 to-accent"
              style={{ height: `${Math.max(4, (n / peak) * 100)}%`, opacity: n ? 1 : 0.2 }}
              title={`${n} 個請求`}
            />
          ))}
        </div>
        <div className="mt-1 flex justify-between font-mono text-[10px] text-muted">
          <span>0</span>
          <span>{Math.round(max)} ms</span>
        </div>
      </div>
    </div>
  );
}
