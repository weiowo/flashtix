"use client";

import { useAuth } from "@/lib/auth";
import { useServer } from "@/lib/server-status";
import { useUI } from "@/lib/ui";
import { Button, Card, Spinner } from "./ui";

/** 沒登入時顯示登入按鈕（打開登入視窗，不離開目前頁面）。 */
export function RequireLogin({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const { status } = useServer();
  const { openAuth } = useUI();
  if (status !== "ready" || loading)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 載入中⋯
      </Card>
    );
  if (!user)
    return (
      <Card className="space-y-4 text-center">
        <p className="text-muted">登入後即可查看你的訂單與票券。</p>
        <Button onClick={openAuth}>登入 / 註冊</Button>
      </Card>
    );
  return <>{children}</>;
}
