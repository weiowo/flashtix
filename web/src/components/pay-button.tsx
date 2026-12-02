"use client";

import { useState } from "react";
import { api, ApiError, friendlyMessage, type Order } from "@/lib/api";
import { useEngineerMode } from "@/lib/engineer-mode";
import { Button, Spinner } from "./ui";

type DemoPayOut = { result: string; order: Order };

export function PayButton({ orderId, onPaid }: { orderId: number; onPaid: (order: Order, result: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const engineer = useEngineerMode();

  async function pay() {
    setBusy(true);
    setError(null);
    try {
      const res = await api<DemoPayOut>(`/api/v1/orders/${orderId}/demo-pay`, { method: "POST" });
      onPaid(res.order, res.result);
    } catch (err) {
      const e = err as ApiError;
      setError(
        e.status === 404
          ? engineer
            ? "這個環境沒有開放模擬付款。"
            : "目前無法付款，請稍後再試。"
          : e.status === 409
            ? "訂單已逾時或取消，無法付款。"
            : friendlyMessage(e),
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-start gap-1">
      <Button onClick={pay} disabled={busy}>
        {busy ? <Spinner /> : "💳"} {engineer ? "模擬付款" : "確認付款（示範）"}
      </Button>
      {error && <span className="text-xs text-bad">{error}</span>}
    </div>
  );
}
