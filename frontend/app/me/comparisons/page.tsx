import Link from 'next/link';
import { redirect } from 'next/navigation';

import EmptyState from '@/components/empty-state';
import PageHeader from '@/components/page-header';
import Pagination from '@/components/me/Pagination';
import { cn } from '@/lib/utils';
import { fetchMe, fetchMyComparisons } from '@/lib/api';

export const dynamic = 'force-dynamic';

const PAGE_SIZE = 20;

function formatTime(value?: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—';
}

export default async function ComparisonsPage({
  searchParams,
}: {
  searchParams: Promise<{ page?: string }>;
}) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);
  if (!me) {
    redirect('/login?next=/me/comparisons');
  }
  const currentPage = Math.max(Number(sp.page) || 1, 1);
  const data = await fetchMyComparisons(currentPage, PAGE_SIZE);
  const totalPages = Math.max(Math.ceil((data?.total ?? 0) / PAGE_SIZE), 1);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="对比记录"
        description="打开记录可导出 Markdown、创建或撤销只读分享链接。"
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
              href={`/me/comparisons/${item.id}`}
              className="surface-card surface-card-hover flex items-center gap-4 px-5 py-4"
            >
              <span className="font-serif text-[16px] italic text-ink-3">
                {String(index + 1).padStart(2, '0')}
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="truncate font-mono text-[13.5px] font-medium text-foreground">
                  {item.repoKeys.join(' vs ')}
                </h2>
                <p className="mt-1 text-[12px] text-ink-3">
                  {formatTime(item.createdAt)} · 规则版本 {item.schemaVersion}
                </p>
              </div>
              <span className={cn('chip-matte', item.shared && 'chip-green')}>
                {item.shared ? '已分享' : '仅自己可见'}
              </span>
            </Link>
          ))}
        </div>
      ) : (
        <EmptyState
          title="还没有对比记录"
          description="去对比工作台生成第一条可追溯的选型结论。"
          action={
            <Link
              href="/compare"
              className="btn-obsidian inline-flex h-8 items-center rounded-full px-4 text-[12.5px] font-medium"
            >
              去深度对比
            </Link>
          }
        />
      )}
      <Pagination page={currentPage} totalPages={totalPages} base="/me/comparisons" />
    </div>
  );
}
