"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { useEngineerMode } from "@/lib/engineer-mode";
import { useUI, type DrawerTab } from "@/lib/ui";
import { GuestButton } from "./guest";

const accountLinks: { tab: DrawerTab; label: string }[] = [
  { tab: "orders", label: "我的訂單" },
  { tab: "tickets", label: "我的票券" },
];

export function Nav() {
  const { user, logout } = useAuth();
  const { drawer, openDrawer, openAuth } = useUI();
  const engineer = useEngineerMode();

  return (
    <header className="sticky top-0 z-20 border-b border-line bg-bg/85 backdrop-blur">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <span className="grid size-7 place-items-center rounded-md bg-accent text-accent-ink">⚡</span>
          FlashTix
        </Link>
        <nav className="order-3 flex w-full gap-1 overflow-x-auto text-sm sm:order-none sm:w-auto">
          {accountLinks.map((l) => (
            <button
              key={l.tab}
              type="button"
              onClick={() => openDrawer(l.tab)}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 ${drawer === l.tab ? "bg-surface-2 font-medium text-ink" : "text-muted hover:text-ink"}`}
            >
              {l.label}
            </button>
          ))}
          {/* 技術說明頁只在工程師模式出現在選單 */}
          {engineer && (
            <Link href="/how-it-works" className="whitespace-nowrap rounded-md px-3 py-1.5 text-muted hover:text-ink">
              運作原理
            </Link>
          )}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-sm">
          {user ? (
            <>
              <span className="hidden max-w-48 truncate text-muted sm:inline">{user.email}</span>
              <button onClick={logout} className="rounded-md px-3 py-1.5 text-muted hover:bg-surface-2 hover:text-ink">
                登出
              </button>
            </>
          ) : (
            <>
              <GuestButton compact />
              <button
                type="button"
                onClick={openAuth}
                className="whitespace-nowrap rounded-md bg-ink px-3 py-1.5 font-medium text-bg hover:opacity-90"
              >
                登入 / 註冊
              </button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
