import Link from 'next/link';
import { notFound, redirect } from 'next/navigation';

import CompareMatrix from '@/components/compare/CompareMatrix';
import ComparisonShareActions from '@/components/me/ComparisonShareActions';
import PageHeader from '@/components/page-header';
import { fetchComparison, fetchMe } from '@/lib/api';

export const dynamic = 'force-dynamic';

export default async function ComparisonDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const [{ id }, me] = await Promise.all([params, fetchMe()]);
  if (!me) {
    redirect(`/login?next=/me/comparisons/${id}`);
  }
  if (!/^\d+$/.test(id)) {
    notFound();
  }
  const comparison = await fetchComparison(id);
  if (!comparison) {
    notFound();
  }

  const title =
    comparison.result.repos.map((repo) => repo.fullName).join(' vs ') ||
    comparison.repoKeys.join(' vs ');

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={title || '仓库对比'}
        description={`${comparison.createdAt ? `生成于 ${comparison.createdAt.slice(0, 16).replace('T', ' ')} · ` : ''}规则版本 ${comparison.schemaVersion}${
          comparison.ideaId ? ` · 关联想法 #${comparison.ideaId}` : ''
        }`}
        actions={
          <Link
            href="/me/comparisons"
            className="text-[13px] font-medium text-muted-foreground hover:text-foreground"
          >
            ← 返回对比记录
          </Link>
        }
      />

      <ComparisonShareActions comparisonId={comparison.id} initialToken={comparison.shareToken} />

      <CompareMatrix result={comparison.result} />
    </div>
  );
}
