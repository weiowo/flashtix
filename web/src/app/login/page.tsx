"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { GuestButton, NewGuestLink } from "@/components/guest";
import { Button, Card, Input, Notice, Spinner } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useGuest } from "@/lib/guest";
import { useServer } from "@/lib/server-status";

export default function LoginPage() {
  const router = useRouter();
  const { login, register } = useAuth();
  const { status } = useServer();
  const [mode, setMode] = useState<"register" | "login">("register");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const guest = useGuest();

  function goNext() {
    const next = new URLSearchParams(window.location.search).get("next");
    router.push(next?.startsWith("/") ? next : "/");
  }

  function autofillGuest() {
    if (!guest) return;
    setMode("login");
    setEmail(guest.email);
    setPassword(guest.password);
    setError(null);
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "register") await register(email, password);
      else await login(email, password);
      goNext();
    } catch (err) {
      const e = err as ApiError;
      setError(
        e.code === "conflict" ? "這個 Email 已經註冊過了，請改用登入。" : e.code === "unauthorized" ? "Email 或密碼錯誤。" : e.message,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md space-y-6 pt-6">
      <div className="space-y-1 text-center">
        <h1 className="text-2xl font-bold">開始試玩</h1>
        <p className="text-sm text-muted">最快的方式：一鍵建立專屬訪客帳號，馬上就能搶票。</p>
      </div>
      <Card className="space-y-3">
        <GuestButton onDone={goNext} />
        <div className="text-center">
          <NewGuestLink onDone={goNext} />
        </div>
      </Card>
      <div className="flex items-center gap-3 text-xs text-muted">
        <span className="h-px flex-1 bg-line" />
        或用 Email（隨便填，不會寄信）
        <span className="h-px flex-1 bg-line" />
      </div>
      <Card>
        <div className="mb-5 grid grid-cols-2 rounded-lg bg-surface-2 p-1 text-sm">
          {(["register", "login"] as const).map((m) => (
            <button
              key={m}
              type="button"
              onClick={() => {
                setMode(m);
                setError(null);
              }}
              className={`rounded-md py-1.5 ${mode === m ? "bg-surface font-medium shadow-sm" : "text-muted"}`}
            >
              {m === "register" ? "註冊" : "登入"}
            </button>
          ))}
        </div>
        <form onSubmit={onSubmit} className="space-y-4">
          {guest && (
            <p className="-mb-1 text-right">
              <button type="button" onClick={autofillGuest} className="text-xs text-accent hover:underline">
                自動填入訪客帳號
              </button>
            </p>
          )}
          <label className="block space-y-1.5 text-sm">
            <span className="font-medium">Email</span>
            <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
          </label>
          <label className="block space-y-1.5 text-sm">
            <span className="font-medium">密碼</span>
            <Input
              type="password"
              required
              minLength={mode === "register" ? 8 : undefined}
              autoComplete={mode === "register" ? "new-password" : "current-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "register" ? "至少 8 個字元" : ""}
            />
          </label>
          {error && <Notice tone="bad">{error}</Notice>}
          <Button type="submit" className="w-full" disabled={busy || status !== "ready"}>
            {busy && <Spinner />}
            {status !== "ready" ? "等待伺服器醒來⋯" : mode === "register" ? "註冊並登入" : "登入"}
          </Button>
        </form>
      </Card>
      <p className="text-center text-xs text-muted">自行註冊的帳號一律是一般會員（USER），無法建立或管理活動。</p>
    </div>
  );
}
