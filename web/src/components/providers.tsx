"use client";

import { AuthProvider } from "@/lib/auth";
import { ServerStatusProvider } from "@/lib/server-status";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ServerStatusProvider>
      <AuthProvider>{children}</AuthProvider>
    </ServerStatusProvider>
  );
}
