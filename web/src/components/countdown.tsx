"use client";

import { useEffect, useState } from "react";

export function useNow(intervalMs = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export function Countdown({ to, onExpire }: { to: string; onExpire?: () => void }) {
  const now = useNow();
  const left = Math.max(0, new Date(to).getTime() - now);
  const expired = left === 0;

  useEffect(() => {
    if (expired) onExpire?.();
  }, [expired, onExpire]);

  const m = Math.floor(left / 60000);
  const s = Math.floor((left % 60000) / 1000);
  const urgent = left < 60_000;
  return (
    <span className={`font-mono tabular-nums ${expired ? "text-muted" : urgent ? "text-bad" : "text-warn"}`}>
      {expired ? "已逾時" : `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`}
    </span>
  );
}
