"use client";

import { OrderList } from "@/components/account/order-list";
import { RequireLogin } from "@/components/require-login";

// 主要入口是頁首的「我的訂單」抽屜；這一頁保留給直接開網址或舊連結。
export default function OrdersPage() {
  return (
    <div className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-2xl font-bold">我的訂單</h1>
        <p className="text-sm text-muted">待付款的訂單會為你保留 10 分鐘，逾時未付款將自動取消，票券會釋出給其他人。</p>
      </header>
      <RequireLogin>
        <OrderList />
      </RequireLogin>
    </div>
  );
}
