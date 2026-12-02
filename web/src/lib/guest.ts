// 「一鍵試玩」的訪客帳號：在瀏覽器產生隨機 Email + 強密碼，透過公開的註冊 API 建立。
//
// 為什麼不用一組共用的 demo 帳號？大家會看到彼此的訂單，也會共用每人每天的 AI 額度。
// 每個訪客一個帳號，存在這個瀏覽器的 localStorage：下次回來還是同一個帳號。
// 這只是丟棄式的 Demo 帳號，所以把密碼存在 localStorage 是可接受的取捨（並顯示給使用者，方便換裝置登入）。

import { useSyncExternalStore } from "react";

export type GuestCreds = {
  email: string;
  password: string;
  /** 是否已經成功註冊過（還沒的話下次先註冊再登入） */
  registered: boolean;
  /** 使用者關掉了帳號資訊卡 */
  dismissed: boolean;
};

export const GUEST_EMAIL_DOMAIN = "demo.flashtix.dev";
const KEY = "flashtix.guest";
const CHANGE = "flashtix:guest";

function randomBytes(n: number): Uint8Array {
  return crypto.getRandomValues(new Uint8Array(n));
}

export function generateGuest(): GuestCreds {
  const id = Array.from(randomBytes(4), (b) => b.toString(16).padStart(2, "0")).join("");
  // 18 bytes → 24 個 base64url 字元（約 144 bits 熵）
  const password = btoa(String.fromCharCode(...randomBytes(18)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
  return { email: `guest-${id}@${GUEST_EMAIL_DOMAIN}`, password, registered: false, dismissed: false };
}

// ---------------------------------------------------------------- localStorage（外部 store）

let cachedRaw: string | null = null;
let cachedValue: GuestCreds | null = null;

export function readGuest(): GuestCreds | null {
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    return null;
  }
  // useSyncExternalStore 要求同樣的資料回傳同一個物件，否則會無限重新渲染
  if (raw === cachedRaw) return cachedValue;
  cachedRaw = raw;
  try {
    const v = raw ? (JSON.parse(raw) as Partial<GuestCreds>) : null;
    cachedValue =
      v && typeof v.email === "string" && typeof v.password === "string"
        ? { email: v.email, password: v.password, registered: !!v.registered, dismissed: !!v.dismissed }
        : null;
  } catch {
    cachedValue = null;
  }
  return cachedValue;
}

export function writeGuest(creds: GuestCreds | null) {
  try {
    if (creds) localStorage.setItem(KEY, JSON.stringify(creds));
    else localStorage.removeItem(KEY);
  } catch {
    // 隱私模式拿不到 localStorage：這次照樣能玩，只是下次會是新的訪客帳號
  }
  window.dispatchEvent(new Event(CHANGE));
}

export function updateGuest(patch: Partial<GuestCreds>) {
  const cur = readGuest();
  if (cur) writeGuest({ ...cur, ...patch });
}

function subscribe(onChange: () => void) {
  const onStorage = (e: StorageEvent) => e.key === KEY && onChange(); // 其他分頁改了
  window.addEventListener(CHANGE, onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(CHANGE, onChange);
    window.removeEventListener("storage", onStorage);
  };
}

/** 目前存在這個瀏覽器的訪客帳號（伺服器端渲染時一律是 null） */
export function useGuest(): GuestCreds | null {
  return useSyncExternalStore(subscribe, readGuest, () => null);
}
