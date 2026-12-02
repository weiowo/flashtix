import type { Metadata } from "next";
import { AccountOverlays } from "@/components/account/overlays";
import { Geist_Mono } from "next/font/google";
import { GuestCard } from "@/components/guest";
import { Nav } from "@/components/nav";
import { Providers } from "@/components/providers";
import { SiteFooter } from "@/components/site-footer";
import { WakeBanner } from "@/components/wake-banner";
import { Suspense } from "react";
import "./globals.css";

const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "FlashTix 線上購票",
  description: "演唱會、活動線上購票：即時餘票、下單保留 10 分鐘、手機出示 QR Code 入場。本站為作品展示，付款為模擬。",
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
          <SiteFooter />
          <AccountOverlays />
        </Providers>
      </body>
    </html>
  );
}
