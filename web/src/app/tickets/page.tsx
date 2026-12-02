"use client";

import { TicketList } from "@/components/account/ticket-list";
import { RequireLogin } from "@/components/require-login";

// 主要入口是頁首的「我的票券」抽屜；這一頁保留給直接開網址或舊連結。
export default function TicketsPage() {
  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold">我的票券</h1>
        <p className="text-sm text-muted">入場時出示 QR Code，經工作人員掃描後即完成入場，每張票限用一次。</p>
      </header>
      <RequireLogin>
        <TicketList />
      </RequireLogin>
    </div>
  );
}
