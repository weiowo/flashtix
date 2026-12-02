import type { Metadata } from "next";
import { AiGuardrails, HowItWorks, LoadTestResults } from "@/components/how-it-works";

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
      <LoadTestResults />
      <AiGuardrails />
    </div>
  );
}
