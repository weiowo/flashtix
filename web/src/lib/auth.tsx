"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, getToken, setToken, type User } from "./api";
import { generateGuest, readGuest, updateGuest, writeGuest } from "./guest";
import { useServer } from "./server-status";

type AuthState = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
  /** 一鍵試玩：用這個瀏覽器的訪客帳號登入（沒有就自動產生並註冊）。喚醒中按也可以，醒來後自動繼續。 */
  playAsGuest: () => Promise<void>;
  /** 丟掉目前的訪客帳號，產生一個全新的再登入 */
  startNewGuest: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const { status, whenReady } = useServer();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (status !== "ready") return;
    const check = getToken()
      ? api<User>("/api/v1/auth/me").then(setUser, () => setUser(null))
      : Promise.resolve();
    check.finally(() => setLoading(false));
  }, [status]);

  useEffect(() => {
    const onLogout = () => setUser(null);
    window.addEventListener("flashtix:logout", onLogout);
    return () => window.removeEventListener("flashtix:logout", onLogout);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const { access_token } = await api<{ access_token: string }>("/api/v1/auth/login", {
      method: "POST",
      body: { email, password },
      auth: false,
    });
    setToken(access_token);
    setUser(await api<User>("/api/v1/auth/me"));
  }, []);

  const register = useCallback(
    async (email: string, password: string) => {
      await api<User>("/api/v1/auth/register", { method: "POST", body: { email, password }, auth: false });
      await login(email, password);
    },
    [login],
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  /** 註冊訪客帳號；409 代表上次其實註冊成功了、只是沒收到回應 → 當作成功 */
  const registerGuest = useCallback(async (c: { email: string; password: string }) => {
    try {
      await api<User>("/api/v1/auth/register", { method: "POST", body: c, auth: false });
    } catch (err) {
      if (!(err instanceof ApiError && err.code === "conflict")) throw err;
    }
  }, []);

  const playAsGuest = useCallback(async () => {
    await whenReady();
    let creds = readGuest();
    if (!creds) {
      creds = generateGuest();
      writeGuest(creds); // 先存起來：就算註冊後網路斷了，下次還是同一組帳密
    }
    if (!creds.registered) {
      await registerGuest(creds);
      updateGuest({ registered: true });
    }
    try {
      await login(creds.email, creds.password);
    } catch (err) {
      // 之前註冊過但登入失敗：Demo 資料庫可能被重置過，用同一組帳密重新註冊
      if (!(creds.registered && err instanceof ApiError && err.code === "unauthorized")) throw err;
      await registerGuest(creds);
      await login(creds.email, creds.password);
    }
  }, [whenReady, registerGuest, login]);

  const startNewGuest = useCallback(async () => {
    await whenReady();
    const fresh = generateGuest();
    // 新帳號註冊成功才換掉舊的：失敗（例如被限流）時舊的訪客帳號還留著
    await registerGuest(fresh);
    writeGuest({ ...fresh, registered: true });
    await login(fresh.email, fresh.password);
  }, [whenReady, registerGuest, login]);

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, playAsGuest, startNewGuest }}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
