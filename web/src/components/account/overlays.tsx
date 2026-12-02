"use client";

import { AuthForm } from "@/components/auth-form";
import { Dialog, Drawer } from "@/components/overlay";
import { RequireLogin } from "@/components/require-login";
import { useUI, type DrawerTab } from "@/lib/ui";
import { OrderList } from "./order-list";
import { TicketList } from "./ticket-list";

const tabs: { id: DrawerTab; label: string }[] = [
  { id: "orders", label: "我的訂單" },
  { id: "tickets", label: "我的票券" },
];

/** 全站共用的登入視窗與「我的訂單 / 我的票券」抽屜 */
export function AccountOverlays() {
  const { authOpen, closeAuth, drawer, openDrawer, closeDrawer } = useUI();
  return (
    <>
      <Drawer
        open={drawer !== null}
        onClose={closeDrawer}
        title="我的帳戶"
        header={
          <div role="tablist" className="grid flex-1 grid-cols-2 rounded-lg bg-surface-2 p-1 text-sm">
            {tabs.map((t) => (
              <button
                key={t.id}
                role="tab"
                type="button"
                aria-selected={drawer === t.id}
                onClick={() => openDrawer(t.id)}
                className={`rounded-md py-1.5 ${drawer === t.id ? "bg-surface font-medium shadow-sm" : "text-muted"}`}
              >
                {t.label}
              </button>
            ))}
          </div>
        }
      >
        <RequireLogin>{drawer === "tickets" ? <TicketList narrow /> : <OrderList />}</RequireLogin>
      </Drawer>
      <Dialog open={authOpen} onClose={closeAuth} title="登入 FlashTix">
        <AuthForm onDone={closeAuth} />
      </Dialog>
    </>
  );
}
