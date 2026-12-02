"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { GuestButton } from "./guest";

const links = [
  { href: "/", label: "活動" },
  { href: "/orders", label: "我的訂單" },
  { href: "/tickets", label: "我的票券" },
  { href: "/how-it-works", label: "運作原理" },
];

export function Nav() {
  const pathname = usePathname();
  const { user, logout } = useAuth();

  return (
    <header className="sticky top-0 z-20 border-b border-line bg-bg/85 backdrop-blur">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
        <Link href="/" className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <span className="grid size-7 place-items-center rounded-md bg-accent text-accent-ink">⚡</span>
          FlashTix
        </Link>
        <nav className="order-3 flex w-full gap-1 overflow-x-auto text-sm sm:order-none sm:w-auto">
          {links.map((l) => {
            const active = l.href === "/" ? pathname === "/" || pathname.startsWith("/events") : pathname.startsWith(l.href);
            return (
              <Link
                key={l.href}
                href={l.href}
                className={`whitespace-nowrap rounded-md px-3 py-1.5 ${active ? "bg-surface-2 font-medium text-ink" : "text-muted hover:text-ink"}`}
              >
                {l.label}
              </Link>
            );
          })}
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
              <Link href="/login" className="whitespace-nowrap rounded-md bg-ink px-3 py-1.5 font-medium text-bg hover:opacity-90">
                登入 / 註冊
              </Link>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
