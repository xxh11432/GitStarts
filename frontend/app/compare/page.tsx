import Link from 'next/link';

import CompareWorkbench from '@/components/compare/CompareWorkbench';
import PageHeader from '@/components/page-header';
import QuotaBadge from '@/components/QuotaBadge';
import {
  fetchComparison,
  fetchIdea,
  fetchMe,
  fetchMyComparisons,
} from '@/lib/api';
import type { ComparisonDetail } from '@/lib/compare';

export const dynamic = 'force-dynamic';

export default async function ComparePage({
  searchParams,
}: {
  searchParams: Promise<{ repos?: string; ideaId?: string }>;
}) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);

  const urlRepos = (typeof sp.repos === 'string' ? sp.repos : '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
    .filter((item) => /^[\w.-]+\/[\w.-]+$/.test(item))
    .filter((item, index, list) => list.findIndex((name) => name.toLowerCase() === item.toLowerCase()) === index)
    .slice(0, 4);
  const parsedIdeaId = Number.parseInt(sp.ideaId ?? '', 10);
  const initialIdeaId = me && Number.isFinite(parsedIdeaId) && parsedIdeaId > 0 ? parsedIdeaId : null;

  // 并行启动 idea 与历史对比查询，消除串行等待
  const [idea, comparisons] = initialIdeaId
    ? await Promise.all([
        fetchIdea(initialIdeaId),
        urlRepos.length === 0 ? fetchMyComparisons(1, 1, initialIdeaId) : Promise.resolve(null),
      ])
    : [null, null];

  let previousComparison: ComparisonDetail | null = null;
  const latest = comparisons?.items?.[0];
  if (latest) {
    previousComparison = await fetchComparison(latest.id);
  }

  const initialRepos = urlRepos.length > 0 ? urlRepos : (previousComparison?.repoKeys ?? []);
  const initialRawText = idea?.rawText ?? '';

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="深度对比"
        description={me
          ? '按 8 个固定维度逐格对照 README 与配置文件，点击「证据」可回溯原文，缺证据处不编造。'
          : '从部署、许可、能力覆盖等 8 个维度比较仓库，点击「证据」查看离线示例。'}
        actions={
          <div className="flex flex-wrap items-center gap-3">
            {me ? (
              <QuotaBadge initial={me.quota} variant="inline" />
            ) : (
              <span className="chip-matte rounded-full px-3 py-1.5">无状态模式 · 仅当前页面有效</span>
            )}
            <Link
              href="/chat?mode=match"
              className="inline-flex h-[32px] items-center rounded-full border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
            >
              去 AI 对话找候选 →
            </Link>
          </div>
        }
      />

      <CompareWorkbench
        key={JSON.stringify([me?.id, initialIdeaId, initialRepos, previousComparison?.id])}
        authenticated={Boolean(me)}
        initialRepos={initialRepos}
        initialIdeaId={initialIdeaId}
        initialRawText={initialRawText}
        initialComparison={previousComparison}
      />
    </div>
  );
}
