"use client";

import { useEngineerMode } from "@/lib/engineer-mode";
import { useServer } from "@/lib/server-status";
import { Button, Spinner } from "./ui";

export function WakeBanner() {
  const { status, elapsed, retry } = useServer();
  const engineer = useEngineerMode();
  if (status === "ready" || status === "checking") return null;

  if (status === "down") {
    return (
      <div className="border-b border-line bg-bad-soft text-bad">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-3 text-sm sm:px-6">
          <span>{engineer ? "伺服器兩分鐘內都沒有回應，可能正在部署或暫時故障。" : "目前無法載入，請稍後再試。"}</span>
          <Button variant="secondary" onClick={retry} className="py-1">
            再試一次
          </Button>
        </div>
      </div>
    );
  }

  // 一般使用者只看到中性的載入狀態；冷啟動 / 免費方案的說明只在工程師模式出現
  if (!engineer) {
    return (
      <div className="border-b border-line bg-surface-2 text-muted" role="status" aria-live="polite">
        <div className="mx-auto flex max-w-5xl items-center gap-2 px-4 py-3 text-sm sm:px-6">
          <Spinner />
          正在準備活動資料⋯
        </div>
      </div>
    );
  }

  const progress = Math.min(95, (elapsed / 50) * 100);
  return (
    <div className="border-b border-line bg-warn-soft text-warn" role="status" aria-live="polite">
      <div className="mx-auto max-w-5xl px-4 py-3 text-sm sm:px-6">
        <div className="flex items-center gap-2 font-medium">
          <Spinner />
          正在喚醒伺服器⋯⋯ {elapsed} 秒
        </div>
        <p className="mt-1 opacity-80">
          後端架在 Render 免費方案，閒置一陣子會休眠，第一次連線大約要等 30–60 秒。醒來之後就很快了。
        </p>
        <div className="mt-2 h-1 overflow-hidden rounded-full bg-warn/20">
          <div className="h-full bg-warn transition-all duration-1000" style={{ width: `${progress}%` }} />
        </div>
      </div>
    </div>
  );
}
