"use client";

import { AuthProvider } from "@/lib/auth";
import { ServerStatusProvider } from "@/lib/server-status";
import { UIProvider } from "@/lib/ui";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ServerStatusProvider>
      <AuthProvider>
        <UIProvider>{children}</UIProvider>
      </AuthProvider>
    </ServerStatusProvider>
  );
}
