// 「工程師模式」開關：預設關閉，畫面只顯示一般使用者看得懂的內容。
// 打開後才顯示技術面板（Idempotency-Key、送出的請求、×3 連點、檢索分數⋯），給想看系統怎麼運作的人。
// 記在 localStorage，下次回來還是同一個設定；做法跟 guest.ts 一樣用 useSyncExternalStore。

import { useSyncExternalStore } from "react";

const KEY = "flashtix.engineer";
const CHANGE = "flashtix:engineer";

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function setEngineerMode(on: boolean) {
  try {
    if (on) localStorage.setItem(KEY, "1");
    else localStorage.removeItem(KEY);
  } catch {
    // 隱私模式拿不到 localStorage：這次照樣切換，只是不會記住
    memory = on;
  }
  window.dispatchEvent(new Event(CHANGE));
}

// localStorage 不能用時的後備值
let memory: boolean | null = null;

function snapshot(): boolean {
  return memory ?? read();
}

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => e.key === KEY && onChange(); // 其他分頁切換了
  window.addEventListener(CHANGE, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGE, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

/** 是否開啟工程師模式（伺服器端渲染時一律是 false） */
export function useEngineerMode(): boolean {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}
