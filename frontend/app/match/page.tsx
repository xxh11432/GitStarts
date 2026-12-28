import { redirect } from 'next/navigation';

import PageHeader from '@/components/page-header';
import QuotaBadge from '@/components/QuotaBadge';
import MatchWorkbench from '@/components/match/MatchWorkbench';
import { fetchMe } from '@/lib/api';

export const dynamic = 'force-dynamic';

export default async function MatchPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string | string[] }>;
}) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);
  const initialQuery = typeof sp.q === 'string' ? sp.q.slice(0, 4000) : '';

  if (!me) {
    const next = initialQuery ? `/match?q=${encodeURIComponent(initialQuery)}` : '/match';
    redirect(`/login?next=${encodeURIComponent(next)}`);
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="语义匹配"
        description="只抽取明确提出的硬条件，在站内 README 索引中多路召回并精排，缺证据处诚实标注「无法确认」。"
        actions={<QuotaBadge initial={me.quota} variant="inline" />}
      />
      <MatchWorkbench initialQuery={initialQuery} />
    </div>
  );
}
