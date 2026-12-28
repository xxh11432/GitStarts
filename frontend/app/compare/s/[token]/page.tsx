import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Lock } from 'lucide-react';

import CompareMatrix from '@/components/compare/CompareMatrix';
import { fetchSharedComparison } from '@/lib/api';

export const dynamic = 'force-dynamic';

export default async function SharedComparisonPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  const shared = await fetchSharedComparison(token).catch(() => null);
  if (!shared) {
    notFound();
  }

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-3 border-b border-hairline pb-6">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="chip-matte chip-gold">
            <Lock className="size-3" aria-hidden />
            只读分享
          </span>
          {shared.createdAt ? (
            <span className="font-mono text-[12px] text-ink-3">{shared.createdAt.slice(0, 16)}</span>
          ) : null}
        </div>
        <h1 className="break-words font-serif text-[28px] font-semibold leading-[1.25] tracking-[-0.02em] text-foreground">
          {shared.result.repos.map((repo) => repo.fullName).join(' vs ') || '仓库对比'}
        </h1>
        <p className="max-w-[720px] text-[14px] text-muted-foreground">
          这是他人分享的对比结果，只展示对比内容，不包含账号与需求原文。
        </p>
      </header>

      <CompareMatrix result={shared.result} />

      <div className="flex flex-wrap items-center gap-5 border-t border-hairline pt-4 text-[13px]">
        <Link href="/compare" className="font-medium text-foreground transition-colors hover:text-gold">
          自己做一个对比 →
        </Link>
        <Link href="/" className="text-muted-foreground transition-colors hover:text-foreground">
          返回首页
        </Link>
      </div>
    </div>
  );
}
