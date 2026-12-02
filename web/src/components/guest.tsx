"use client";

import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { updateGuest, useGuest } from "@/lib/guest";
import { useServer } from "@/lib/server-status";
import { Button, Spinner } from "./ui";

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return err instanceof Error ? err.message : "發生錯誤，請再試一次";
}

/** 「一鍵試玩」按鈕：伺服器還在喚醒時也能先按，醒來後自動完成註冊 + 登入。 */
export function GuestButton({
  compact = false,
  onDone,
  className = "",
}: {
  compact?: boolean;
  onDone?: () => void;
  className?: string;
}) {
  const { playAsGuest } = useAuth();
  const { status } = useServer();
  const guest = useGuest();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function onClick() {
    setError(null);
    setBusy(true);
    try {
      await playAsGuest();
      onDone?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const waiting = busy && status !== "ready";
  const label = waiting
    ? compact
      ? "喚醒中⋯"
      : "伺服器喚醒中，醒來後自動登入⋯"
    : busy
      ? "登入中⋯"
      : "⚡ 一鍵試玩";

  if (compact) {
    return (
      <span className={`relative inline-flex ${className}`}>
        <button
          onClick={onClick}
          disabled={busy}
          title="自動建立一個專屬的訪客帳號並登入"
          className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md bg-accent px-3 py-1.5 font-medium text-accent-ink hover:brightness-110 disabled:opacity-60"
        >
          {busy && <Spinner className="size-3.5" />}
          {label}
        </button>
        {error && (
          <span role="alert" className="absolute right-0 top-full mt-1 w-56 rounded-md bg-bad-soft px-2 py-1 text-xs text-bad shadow">
            {error}
          </span>
        )}
      </span>
    );
  }

  return (
    <div className={`space-y-2 ${className}`}>
      <Button onClick={onClick} disabled={busy} className="w-full py-3 text-base">
        {busy && <Spinner />}
        {label}
      </Button>
      <p className="text-center text-xs text-muted">
        {guest ? (
          <>
            繼續使用這個瀏覽器的訪客帳號
            <span className="block font-mono">{guest.email}</span>
          </>
        ) : (
          "不用填任何資料：自動建立一個只屬於你的訪客帳號"
        )}
      </p>
      {error && (
        <p role="alert" className="rounded-lg bg-bad-soft px-3 py-2 text-sm text-bad">
          {error}
        </p>
      )}
    </div>
  );
}

/** 「換一個新的訪客帳號」小連結 */
export function NewGuestLink({ onDone, className = "" }: { onDone?: () => void; className?: string }) {
  const { startNewGuest } = useAuth();
  const guest = useGuest();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!guest) return null;

  async function onClick() {
    setError(null);
    setBusy(true);
    try {
      await startNewGuest();
      onDone?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className={className}>
      <button type="button" onClick={onClick} disabled={busy} className="text-xs text-muted underline-offset-2 hover:text-ink hover:underline">
        {busy ? "建立新的訪客帳號⋯" : "↺ 換一個新的訪客帳號重新開始"}
      </button>
      {error && <span className="ml-2 text-xs text-bad">{error}</span>}
    </span>
  );
}

function CopyField({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex min-w-0 items-center gap-2">
      <span className="w-8 shrink-0 text-muted">{label}</span>
      <code className="min-w-0 truncate rounded bg-surface px-1.5 py-0.5 font-mono text-ink">
        {value}
      </code>
      <button
        type="button"
        onClick={() => {
          navigator.clipboard?.writeText(value).then(
            () => {
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            },
            () => {},
          );
        }}
        className="shrink-0 rounded px-1.5 py-0.5 text-muted hover:bg-surface hover:text-ink"
      >
        {copied ? "已複製" : "複製"}
      </button>
    </div>
  );
}

/** 以訪客身分登入時，顯示帳密的小卡（可關閉），方便換裝置再登入。 */
export function GuestCard() {
  const { user } = useAuth();
  const guest = useGuest();
  if (!user || !guest || guest.dismissed || user.email !== guest.email) return null;

  return (
    <div className="mx-auto w-full max-w-5xl px-4 pt-4 sm:px-6">
      <div className="relative rounded-xl border border-line bg-surface-2 p-4 pr-10 text-sm" role="note">
        <button
          type="button"
          onClick={() => updateGuest({ dismissed: true })}
          aria-label="關閉"
          className="absolute right-2 top-2 grid size-7 place-items-center rounded-md text-muted hover:bg-surface hover:text-ink"
        >
          ✕
        </button>
        <p className="font-medium">你正在使用專屬的訪客帳號</p>
        <p className="mt-0.5 text-xs text-muted">
          帳密記在這個瀏覽器，下次回來按「一鍵試玩」還是同一個帳號；換裝置時可以用下面這組登入。
        </p>
        <div className="mt-3 grid gap-1.5 text-xs sm:grid-cols-2">
          <CopyField label="帳號" value={guest.email} />
          <CopyField label="密碼" value={guest.password} />
        </div>
        <NewGuestLink className="mt-3 block" />
      </div>
    </div>
  );
}
