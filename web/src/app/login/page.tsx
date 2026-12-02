"use client";

import { useRouter } from "next/navigation";
import { AuthForm } from "@/components/auth-form";

// 主要的登入入口是活動頁上的登入視窗；這一頁保留給直接開網址或舊連結。
export default function LoginPage() {
  const router = useRouter();

  function goNext() {
    const next = new URLSearchParams(window.location.search).get("next");
    router.push(next?.startsWith("/") ? next : "/");
  }

  return (
    <div className="mx-auto max-w-md space-y-6 pt-6">
      <div className="space-y-1 text-center">
        <h1 className="text-2xl font-bold">登入 FlashTix</h1>
        <p className="text-sm text-muted">還沒有帳號？一鍵建立專屬訪客帳號，馬上就能購票。</p>
      </div>
      <AuthForm onDone={goNext} />
    </div>
  );
}
