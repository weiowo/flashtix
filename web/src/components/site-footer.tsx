import Link from "next/link";

export function SiteFooter() {
  return (
    <footer className="border-t border-line py-6 text-xs text-muted">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-center gap-x-4 gap-y-2 px-4 text-center sm:px-6">
        <span>本站為作品展示，不會實際扣款。</span>
        <Link href="/how-it-works" className="hover:text-ink hover:underline">
          運作原理
        </Link>
      </div>
    </footer>
  );
}
