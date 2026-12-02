"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useEngineerMode } from "@/lib/engineer-mode";

const WIDTH = 304; // px；手機上會再縮到螢幕寬度內

/**
 * 工程師模式才出現的 ⓘ 按鈕：點一下（手機上點擊也行，不靠 hover）打開技術說明。
 * 用 fixed 定位並夾在視窗範圍內，靠近螢幕邊緣也不會被切掉。
 */
export function InfoTip({ title, children }: { title: string; children: React.ReactNode }) {
  const engineer = useEngineerMode();
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();

  const close = useCallback(() => setPos(null), []);

  function toggle() {
    if (pos) return close();
    const r = btn.current!.getBoundingClientRect();
    const width = Math.min(WIDTH, window.innerWidth - 16);
    const left = Math.min(Math.max(8, r.left + r.width / 2 - width / 2), window.innerWidth - width - 8);
    setPos({ top: r.bottom + 8, left, width });
  }

  useEffect(() => {
    if (!pos) return;
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !btn.current?.contains(t)) close();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    // 頁面捲動時位置會跑掉 → 關閉；說明框自己內部捲動不算
    const onScroll = (e: Event) => !panel.current?.contains(e.target as Node) && close();
    window.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", close);
    };
  }, [pos, close]);

  if (!engineer) return null;
  return (
    <>
      <button
        ref={btn}
        type="button"
        onClick={toggle}
        aria-expanded={!!pos}
        aria-controls={id}
        aria-label={`技術說明：${title}`}
        className={`inline-grid size-5 shrink-0 place-items-center rounded-full border text-[11px] font-semibold leading-none transition ${
          pos ? "border-info bg-info text-bg" : "border-info/50 text-info hover:bg-info-soft"
        }`}
      >
        i
      </button>
      {pos && (
        <div
          ref={panel}
          id={id}
          role="dialog"
          aria-label={title}
          style={{ top: pos.top, left: pos.left, width: pos.width }}
          className="fixed z-30 max-h-[60dvh] space-y-2 overflow-y-auto rounded-xl border border-info/40 bg-surface p-4 text-left text-xs leading-relaxed font-normal text-muted shadow-xl"
        >
          <p className="text-sm font-semibold text-ink">{title}</p>
          {children}
        </div>
      )}
    </>
  );
}

/** popover 裡的程式碼片段 */
export function TipCode({ children }: { children: React.ReactNode }) {
  return <pre className="whitespace-pre-wrap break-all rounded-md bg-surface-2 px-2.5 py-2 font-mono text-[11px] text-muted">{children}</pre>;
}
