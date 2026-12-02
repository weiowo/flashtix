import type { TicketType } from "@/lib/api";
import { formatPrice } from "@/lib/format";

export function StockBar({ tt }: { tt: TicketType }) {
  const ratio = tt.total_quantity ? tt.available_quantity / tt.total_quantity : 0;
  const tone = tt.available_quantity === 0 ? "bg-muted" : ratio < 0.2 ? "bg-bad" : ratio < 0.5 ? "bg-warn" : "bg-ok";
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between text-xs text-muted">
        <span>
          剩餘 <strong className="font-mono text-base text-ink tabular-nums">{tt.available_quantity}</strong> / {tt.total_quantity}
        </span>
        <span>每人限購 {tt.max_per_user} 張</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div className={`h-full ${tone} transition-all duration-700`} style={{ width: `${ratio * 100}%` }} />
      </div>
    </div>
  );
}

export function TicketTypeName({ tt }: { tt: TicketType }) {
  return (
    <div className="flex items-baseline gap-3">
      <span className="font-semibold">{tt.name}</span>
      <span className="text-sm text-muted">{formatPrice(tt.price)}</span>
    </div>
  );
}
