import type { Metadata } from "next";
import { Geist_Mono } from "next/font/google";
import { GuestCard } from "@/components/guest";
import { Nav } from "@/components/nav";
import { Providers } from "@/components/providers";
import { WakeBanner } from "@/components/wake-banner";
import { Suspense } from "react";
import "./globals.css";

const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "FlashTix 搶票 Demo",
  description: "高併發搶票系統的互動 Demo：防超賣、冪等下單、逾時釋放、模擬付款與電子票券。",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-Hant-TW" className={`${geistMono.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col font-sans">
        <Providers>
          <Suspense fallback={<div className="h-14 border-b border-line" />}>
            <Nav />
          </Suspense>
          <WakeBanner />
          <GuestCard />
          <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 sm:px-6">{children}</main>
          <footer className="border-t border-line py-6 text-center text-xs text-muted">
            FlashTix 是作品集用的 Demo：付款是模擬的，不會真的扣款。
          </footer>
        </Providers>
      </body>
    </html>
  );
}
