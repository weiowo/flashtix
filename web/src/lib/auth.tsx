"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, setToken, type User } from "./api";
import { useServer } from "./server-status";

type AuthState = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const { status } = useServer();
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

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>{children}</AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
