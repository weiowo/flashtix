"use client";

import { useAuth } from "@/lib/auth";
import { useServer } from "@/lib/server-status";
import { ButtonLink, Card, Spinner } from "./ui";

export function RequireLogin({ next, children }: { next: string; children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const { status } = useServer();
  if (status !== "ready" || loading)
    return (
      <Card className="flex items-center gap-3 text-muted">
        <Spinner /> 載入中⋯
      </Card>
    );
  if (!user)
    return (
      <Card className="space-y-4 text-center">
        <p className="text-muted">登入後才看得到這一頁。</p>
        <ButtonLink href={`/login?next=${next}`}>登入 / 註冊</ButtonLink>
      </Card>
    );
  return <>{children}</>;
}
