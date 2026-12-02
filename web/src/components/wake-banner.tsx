"use client";

import { WakeTip } from "@/components/event/tips";
import { useServer } from "@/lib/server-status";
import { Button, Spinner } from "./ui";

export function WakeBanner() {
  const { status, retry } = useServer();
  if (status === "ready" || status === "checking") return null;

  if (status === "down") {
    return (
      <div className="border-b border-line bg-bad-soft text-bad">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-6">
          <span>目前無法載入，請稍後再試。</span>
          <Button variant="secondary" onClick={retry} className="py-1">
            再試一次
          </Button>
        </div>
      </div>
    );
  }

  // 一般文案只顯示中性的載入狀態；冷啟動 / 免費方案的說明放在「實作細節」裡
  return (
    <div className="border-b border-line bg-surface-2 text-muted" role="status" aria-live="polite">
      <div className="mx-auto flex max-w-5xl items-center gap-2 px-4 py-3 text-sm sm:px-6">
        <Spinner />
        正在準備活動資料⋯
        <WakeTip />
      </div>
    </div>
  );
}
