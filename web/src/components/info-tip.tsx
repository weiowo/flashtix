"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";

const WIDTH = 320; // px；手機上會再縮到螢幕寬度內
const GAP = 8;

type Pos = { left: number; width: number; maxHeight: number } & ({ top: number } | { bottom: number });

/**
 * 每個功能旁邊的「實作細節」小標籤，打開後顯示技術說明。
 * - 滑鼠：移上去就顯示，移開就收起；點一下會「釘住」，再點一次或點外面才關。
 * - 觸控：點一下打開 / 再點一下關閉（不依賴 hover）。
 * - 鍵盤：Tab 到標籤上就顯示，Esc 關閉。
 * 說明框用 fixed 定位並夾在視窗範圍內，下方空間不夠時改往上開，手機上也不會超出螢幕。
 */
export function InfoTip({ title, children }: { title: string; children: React.ReactNode }) {
  const [pos, setPos] = useState<Pos | null>(null);
  const [pinned, setPinned] = useState(false);
  const btn = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastPointer = useRef<string>("");
  const id = useId();

  const cancelHide = () => {
    if (hideTimer.current) clearTimeout(hideTimer.current);
    hideTimer.current = null;
  };

  const close = useCallback(() => {
    cancelHide();
    setPos(null);
    setPinned(false);
  }, []);

  const open = useCallback(() => {
    cancelHide();
    const el = btn.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const width = Math.min(WIDTH, vw - GAP * 2);
    const left = Math.min(Math.max(GAP, r.left + r.width / 2 - width / 2), vw - width - GAP);
    const below = vh - r.bottom - GAP * 2;
    const above = r.top - GAP * 2;
    // 下方不夠放（< 240px）且上方比較寬 → 往上開
    setPos(
      below < 240 && above > below
        ? { left, width, bottom: vh - r.top + GAP, maxHeight: Math.min(above, vh * 0.6) }
        : { left, width, top: r.bottom + GAP, maxHeight: Math.min(below, vh * 0.6) },
    );
  }, []);

  const scheduleHide = () => {
    if (pinned) return;
    cancelHide();
    hideTimer.current = setTimeout(close, 150);
  };

  function onClick() {
    if (!pos) {
      open();
      setPinned(true);
    } else if (lastPointer.current === "mouse" && !pinned) {
      setPinned(true); // 滑鼠移上去已經打開了：點一下改成釘住，方便選取 / 捲動內容
    } else {
      close();
    }
  }

  useEffect(() => {
    if (!pos) return;
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!panel.current?.contains(t) && !btn.current?.contains(t)) close();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const inside = panel.current?.contains(document.activeElement);
      close();
      if (inside) btn.current?.focus();
    };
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

  useEffect(() => cancelHide, []);

  const hoverHandlers = {
    onPointerEnter: (e: React.PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      if (pos) cancelHide();
      else open();
    },
    onPointerLeave: (e: React.PointerEvent) => e.pointerType === "mouse" && scheduleHide(),
  };

  return (
    <>
      <button
        ref={btn}
        type="button"
        {...hoverHandlers}
        onPointerDown={(e) => (lastPointer.current = e.pointerType)}
        onKeyDown={() => (lastPointer.current = "keyboard")}
        onClick={onClick}
        onFocus={(e) => {
          // 只有鍵盤聚焦（:focus-visible）才自動打開；觸控點擊交給 onClick
          if (!pos && e.currentTarget.matches(":focus-visible")) open();
        }}
        onBlur={(e) => {
          if (!pinned && !panel.current?.contains(e.relatedTarget as Node)) close();
        }}
        aria-expanded={!!pos}
        aria-controls={pos ? id : undefined}
        aria-label={`實作細節：${title}`}
        className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-1.5 py-px align-middle text-[10px] font-normal leading-4 whitespace-nowrap transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-info ${
          pos ? "border-info/60 bg-info-soft text-info" : "border-line text-muted hover:border-info/50 hover:text-info"
        }`}
      >
        <svg aria-hidden viewBox="0 0 16 16" className="size-3" fill="none" stroke="currentColor" strokeWidth="1.5">
          <circle cx="8" cy="8" r="6.5" />
          <path d="M8 7.2v4M8 4.8v.01" strokeLinecap="round" />
        </svg>
        實作細節
      </button>
      {pos && (
        <div
          ref={panel}
          id={id}
          role="dialog"
          aria-label={title}
          {...hoverHandlers}
          onBlur={(e) => {
            const to = e.relatedTarget as Node | null;
            if (!pinned && !panel.current?.contains(to) && to !== btn.current) close();
          }}
          style={pos}
          className="fixed z-30 space-y-2 overflow-y-auto overscroll-contain rounded-xl border border-info/40 bg-surface p-4 text-left text-xs leading-relaxed font-normal text-muted shadow-xl"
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
