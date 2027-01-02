import Link from 'next/link';
import { redirect } from 'next/navigation';

import EmptyState from '@/components/empty-state';
import PageHeader from '@/components/page-header';
import { fetchMe, fetchMyIdeas } from '@/lib/api';

export const dynamic = 'force-dynamic';

function formatTime(value?: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—';
}

export default async function IdeasPage() {
  const me = await fetchMe();
  if (!me) {
    redirect('/login?next=/me/ideas');
  }
  const page = await fetchMyIdeas(1, 50);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="保存的想法"
        description="需求会被结构化保存，可直接带入匹配或深度对比。"
        actions={
          <Link href="/me" className="text-[13px] font-medium text-muted-foreground hover:text-foreground">
            ← 返回个人中心
          </Link>
        }
      />

      {page?.items.length ? (
        <div className="flex flex-col gap-3">
          {page.items.map((idea, index) => (
            <article key={idea.id} className="surface-card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-baseline gap-2.5">
                    <span className="font-serif text-[16px] italic text-ink-3">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                    <h2 className="text-[15px] font-semibold text-foreground">
                      {idea.title || `想法 #${idea.id}`}
                    </h2>
                  </div>
                  <p className="mt-1 text-[12px] text-ink-3">
                    第 {idea.revision} 版 · {formatTime(idea.updatedAt)}
                  </p>
                </div>
                <Link
                  href={`/compare?ideaId=${idea.id}`}
                  className="inline-flex h-[30px] items-center rounded-full border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
                >
                  继续对比 →
                </Link>
              </div>
              <p className="mt-3 whitespace-pre-wrap border-l-2 border-hairline-strong pl-3.5 text-[13px] leading-relaxed text-muted-foreground">
                {idea.rawText}
              </p>
            </article>
          ))}
        </div>
      ) : (
        <EmptyState
          title="还没有保存的想法"
          description="在 AI 对话中用精准匹配描述需求，提取的条件会自动保存在这里。"
          action={
            <Link
              href="/chat?mode=match"
              className="btn-obsidian inline-flex h-8 items-center rounded-full px-4 text-[12.5px] font-medium"
            >
              去 AI 对话匹配
            </Link>
          }
        />
      )}
    </div>
  );
}
