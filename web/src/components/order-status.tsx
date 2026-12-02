import type { OrderStatus } from "@/lib/api";
import { Badge } from "./ui";

const map: Record<OrderStatus, { label: string; tone: "warn" | "ok" | "neutral" | "bad" | "info" }> = {
  PENDING: { label: "待付款", tone: "warn" },
  PAID: { label: "已付款", tone: "ok" },
  EXPIRED: { label: "已逾時", tone: "neutral" },
  CANCELLED: { label: "已取消", tone: "neutral" },
  REFUNDED: { label: "已退款", tone: "info" },
};

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const s = map[status] ?? { label: status, tone: "neutral" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}
