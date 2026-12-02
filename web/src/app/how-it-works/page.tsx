import type { Metadata } from "next";
import { HowItWorks } from "@/components/how-it-works";
import { Card } from "@/components/ui";

export const metadata: Metadata = { title: "運作原理｜FlashTix" };

export default function HowItWorksPage() {
  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-3xl font-bold tracking-tight">搶票系統怎麼做到「不出錯」？</h1>
        <p className="max-w-2xl text-muted">
          熱門演唱會開賣的那一秒，成千上萬人同時按下購買。FlashTix 用四個機制保證：不超賣、不重複扣款、沒付款的票會回來、付款通知重送也不會多發票。
        </p>
      </header>
      <HowItWorks />
      <Card className="space-y-3 text-sm">
        <h2 className="text-lg font-semibold">🤖 AI 功能的花費護欄</h2>
        <p className="text-muted">
          活動頁的「AI 問答」會呼叫 Claude，每次都要花錢，所以在呼叫模型<strong className="text-ink">之前</strong>就會依序檢查：
        </p>
        <ol className="list-decimal space-y-1 pl-5 text-muted">
          <li>必須登入（未登入的請求連 AI 模組都進不去）</li>
          <li>Prompt Injection 偵測、個資（手機、Email）遮罩</li>
          <li>同一個人同時只能有一個 AI 請求；每分鐘、每天都有次數上限</li>
          <li>全站每日花費上限，用完當天就停用</li>
          <li>找不到相關政策內容時直接回覆「沒有資料」，完全不呼叫模型</li>
        </ol>
        <p className="text-muted">
          不想花錢？「政策搜尋」只做向量 + 關鍵字檢索，不會呼叫 LLM，可以無限使用。
        </p>
      </Card>
    </div>
  );
}
