"use client";

import Link from "next/link";
import { setEngineerMode, useEngineerMode } from "@/lib/engineer-mode";

export function SiteFooter() {
  const engineer = useEngineerMode();
  return (
    <footer className="border-t border-line py-6 text-xs text-muted">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-center gap-x-4 gap-y-2 px-4 text-center sm:px-6">
        <span>本站為作品展示，不會實際扣款。</span>
        {engineer && (
          <Link href="/how-it-works" className="hover:text-ink hover:underline">
            運作原理
          </Link>
        )}
        <label className="inline-flex cursor-pointer items-center gap-2 select-none hover:text-ink">
          <span>工程師模式</span>
          <button
            type="button"
            role="switch"
            aria-checked={engineer}
            aria-label="工程師模式"
            title="顯示技術細節：冪等鍵、送出的請求、連點測試等"
            onClick={() => setEngineerMode(!engineer)}
            className={`relative inline-flex h-4 w-7 shrink-0 items-center rounded-full transition ${engineer ? "bg-accent" : "bg-muted/40"}`}
          >
            <span
              className={`inline-block size-3 rounded-full bg-surface shadow transition ${engineer ? "translate-x-3.5" : "translate-x-0.5"}`}
            />
          </button>
        </label>
      </div>
    </footer>
  );
}
