"use client";

// 單頁體驗用的全站 UI 狀態：登入視窗、「我的訂單 / 我的票券」側邊抽屜。
// 任何元件都可以打開它們，使用者不用離開目前的頁面。

import { createContext, useCallback, useContext, useMemo, useState } from "react";

export type DrawerTab = "orders" | "tickets";

type UIState = {
  authOpen: boolean;
  openAuth: () => void;
  closeAuth: () => void;
  drawer: DrawerTab | null;
  openDrawer: (tab: DrawerTab) => void;
  closeDrawer: () => void;
};

const UIContext = createContext<UIState | null>(null);

export function UIProvider({ children }: { children: React.ReactNode }) {
  const [authOpen, setAuthOpen] = useState(false);
  const [drawer, setDrawer] = useState<DrawerTab | null>(null);

  const openAuth = useCallback(() => setAuthOpen(true), []);
  const closeAuth = useCallback(() => setAuthOpen(false), []);
  const openDrawer = useCallback((tab: DrawerTab) => setDrawer(tab), []);
  const closeDrawer = useCallback(() => setDrawer(null), []);

  const value = useMemo(
    () => ({ authOpen, openAuth, closeAuth, drawer, openDrawer, closeDrawer }),
    [authOpen, openAuth, closeAuth, drawer, openDrawer, closeDrawer],
  );
  return <UIContext.Provider value={value}>{children}</UIContext.Provider>;
}

export function useUI() {
  const ctx = useContext(UIContext);
  if (!ctx) throw new Error("useUI must be used within UIProvider");
  return ctx;
}
