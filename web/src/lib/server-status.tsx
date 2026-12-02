"use client";

// Render 免費方案閒置 15 分鐘後會休眠，下一個請求要等容器重新啟動（約 30–60 秒）。
// 這裡在網站一打開就先打 /health 把它叫醒，並讓其他元件知道「伺服器準備好了沒」。

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { API_BASE_URL } from "./api";

type Status = "checking" | "waking" | "ready" | "down";

type ServerState = {
  status: Status;
  elapsed: number;
  retry: () => void;
  /** 伺服器醒了就 resolve；判定故障（down）就 reject。讓按鈕在喚醒期間也能先按，醒來後自動繼續。 */
  whenReady: () => Promise<void>;
};

const ServerContext = createContext<ServerState>({
  status: "checking",
  elapsed: 0,
  retry: () => {},
  whenReady: () => Promise.resolve(),
});

type Waiter = { resolve: () => void; reject: (err: Error) => void };

const SLOW_AFTER_MS = 2500; // 超過這個時間還沒回應 → 判定在冷啟動，顯示喚醒畫面
const GIVE_UP_AFTER_MS = 120_000;

export function ServerStatusProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<Status>("checking");
  const [elapsed, setElapsed] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const startedAt = useRef(0);
  const statusRef = useRef<Status>("checking");
  const waiters = useRef<Waiter[]>([]);

  useEffect(() => {
    statusRef.current = status;
    if (status !== "ready" && status !== "down") return;
    const pending = waiters.current;
    waiters.current = [];
    for (const w of pending) {
      if (status === "ready") w.resolve();
      else w.reject(new Error("伺服器沒有回應，請稍後再試"));
    }
  }, [status]);

  const whenReady = useCallback(
    () =>
      statusRef.current === "ready"
        ? Promise.resolve()
        : new Promise<void>((resolve, reject) => waiters.current.push({ resolve, reject })),
    [],
  );

  useEffect(() => {
    let cancelled = false;
    startedAt.current = Date.now();
    const slowTimer = setTimeout(() => !cancelled && setStatus((s) => (s === "checking" ? "waking" : s)), SLOW_AFTER_MS);
    const tick = setInterval(() => !cancelled && setElapsed(Math.floor((Date.now() - startedAt.current) / 1000)), 1000);

    async function ping() {
      while (!cancelled && Date.now() - startedAt.current < GIVE_UP_AFTER_MS) {
        try {
          const ctrl = new AbortController();
          const t = setTimeout(() => ctrl.abort(), 20_000);
          const res = await fetch(`${API_BASE_URL}/health`, { signal: ctrl.signal, cache: "no-store" });
          clearTimeout(t);
          if (res.ok) {
            if (!cancelled) setStatus("ready");
            return;
          }
        } catch {
          // 冷啟動期間 Render 可能直接斷線或回 502：稍等再試
        }
        await new Promise((r) => setTimeout(r, 3000));
      }
      if (!cancelled) setStatus("down");
    }
    ping();
    return () => {
      cancelled = true;
      clearTimeout(slowTimer);
      clearInterval(tick);
    };
  }, [attempt]);

  const retry = useCallback(() => {
    setStatus("checking");
    setElapsed(0);
    setAttempt((a) => a + 1);
  }, []);

  return <ServerContext.Provider value={{ status, elapsed, retry, whenReady }}>{children}</ServerContext.Provider>;
}

export function useServer() {
  return useContext(ServerContext);
}
