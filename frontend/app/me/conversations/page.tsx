import Link from 'next/link';
import { redirect } from 'next/navigation';

import EmptyState from '@/components/empty-state';
import PageHeader from '@/components/page-header';
import Pagination from '@/components/me/Pagination';
import { fetchMe, fetchMyConversations } from '@/lib/api';

export const dynamic = 'force-dynamic';

const PAGE_SIZE = 20;

const MODE_LABELS: Record<string, string> = {
  chat: 'AI 对话',
  match: '语义匹配',
  compare: '深度对比',
};

function formatTime(value?: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—';
}

export default async function ConversationsPage({
  searchParams,
}: {
  searchParams: Promise<{ page?: string }>;
}) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);
  if (!me) {
    redirect('/login?next=/me/conversations');
  }
  const currentPage = Math.max(Number(sp.page) || 1, 1);
  const data = await fetchMyConversations(currentPage, PAGE_SIZE);
  const totalPages = Math.max(Math.ceil((data?.total ?? 0) / PAGE_SIZE), 1);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="会话历史"
        description="会话按账号保存，重新登录后仍可回看。"
        actions={
          <Link href="/me" className="text-[13px] font-medium text-muted-foreground hover:text-foreground">
            ← 返回个人中心
          </Link>
        }
      />

      {data?.items.length ? (
        <div className="flex flex-col gap-2.5">
          {data.items.map((item, index) => (
            <Link
              key={item.id}
              href={`/me/conversations/${item.id}`}
              className="surface-card surface-card-hover flex items-center gap-4 px-5 py-4"
            >
              <span className="font-serif text-[16px] italic text-ink-3">
                {String(index + 1).padStart(2, '0')}
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="truncate text-[14px] font-medium text-foreground">
                  {item.title || `会话 #${item.id}`}
                </h2>
                <p className="mt-1 text-[12px] text-ink-3">
                  {MODE_LABELS[item.mode] ?? item.mode} · {item.messageCount} 条消息 ·{' '}
                  {formatTime(item.updatedAt)}
                </p>
              </div>
              {item.ideaId ? <span className="chip-matte">想法 #{item.ideaId}</span> : null}
            </Link>
          ))}
        </div>
      ) : (
        <EmptyState
          title="还没有会话记录"
          description="去 AI 对话提问，会话会自动保存。"
          action={
            <Link
              href="/chat"
              className="btn-obsidian inline-flex h-8 items-center rounded-full px-4 text-[12.5px] font-medium"
            >
              去 AI 对话
            </Link>
          }
        />
      )}
      <Pagination page={currentPage} totalPages={totalPages} base="/me/conversations" />
    </div>
  );
}
