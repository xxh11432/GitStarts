import Link from 'next/link';
import { ArrowLeft, ArrowRight } from 'lucide-react';

import CompareAddButton from '@/components/compare/CompareAddButton';
import EmptyState from '@/components/empty-state';
import FilterBar from '@/components/FilterBar';
import PageHeader from '@/components/page-header';
import RepoCard from '@/components/repo-card';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { fetchFavoriteStatuses, fetchMe, fetchMeta, fetchRepos } from '@/lib/api';
import { formatStarDelta, languageColor, repoDescription } from '@/lib/labels';
import {
  activeFilterCount,
  CATALOG_SORTS,
  hasCatalog,
  readRepoFilters,
  reposHref,
  SORTS,
} from '@/lib/repo-query';
import { cn } from '@/lib/utils';

export const dynamic = 'force-dynamic';

interface PageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

const PAGE_SIZE = 20;

export default async function ReposPage({ searchParams }: PageProps) {
  const [sp, meta, me] = await Promise.all([searchParams, fetchMeta(), fetchMe()]);
  const catalog = hasCatalog(meta);
  const params = readRepoFilters(sp, catalog);

  const rawPage = typeof sp.page === 'string' ? parseInt(sp.page, 10) : 1;
  const page = Number.isFinite(rawPage) && rawPage > 0 ? rawPage : 1;

  const view = sp.view === 'list' ? 'list' : 'grid';
  const filters = { ...params, view };
  const result = await fetchRepos({ ...params, page, size: PAGE_SIZE });
  const favorites =
    me && result.items.length > 0
      ? await fetchFavoriteStatuses(result.items.map((repo) => repo.fullName))
      : null;

  const totalPages = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
  const hasFilters = activeFilterCount(filters) > 0;
  const outOfRange = result.total > 0 && page > totalPages;
  const prevPage = page > totalPages ? totalPages : Math.max(1, page - 1);
  const sorts = catalog ? { ...CATALOG_SORTS, ...SORTS } : SORTS;
  const monthly = filters.sort === 'starDelta30d';

  return (
    <div className="flex flex-col gap-7">
      <PageHeader
        title="仓库库"
        description={
          catalog
            ? '按学习方向、部署形态、语言与开源许可组合筛选，勾选任意 2–4 个即可直接进入 8 维证据对比。'
            : '按平台、分类、语言与许可组合筛选。'
        }
        actions={
          <Link
            href="/chat?mode=match"
            className="inline-flex h-[34px] items-center rounded-full border border-hairline bg-card px-4 text-[13px] font-medium text-foreground shadow-sm transition-colors hover:border-hairline-strong hover:bg-secondary"
          >
            AI 对话选型 →
          </Link>
        }
      />

      <div className="grid gap-8 md:grid-cols-[212px_minmax(0,1fr)] lg:gap-9">
        <FilterBar key={filters.q ?? 'all'} meta={meta} current={filters} />

        <div className="flex min-w-0 flex-col gap-4">
          {/* 行内搜索、排序与视图切换 */}
          <div className="flex flex-wrap items-center gap-2.5">
            <form action="/repos" method="get" className="flex min-w-[200px] flex-1 gap-2">
              {filters.pool ? <input type="hidden" name="pool" value={filters.pool} /> : null}
              {filters.track ? <input type="hidden" name="track" value={filters.track} /> : null}
              {filters.language ? (
                <input type="hidden" name="language" value={filters.language} />
              ) : null}
              {filters.category ? (
                <input type="hidden" name="category" value={filters.category} />
              ) : null}
              {filters.platform ? (
                <input type="hidden" name="platform" value={filters.platform} />
              ) : null}
              {filters.license ? (
                <input type="hidden" name="license" value={filters.license} />
              ) : null}
              {filters.difficulty ? (
                <input type="hidden" name="difficulty" value={filters.difficulty} />
              ) : null}
              {filters.deployMode ? (
                <input type="hidden" name="deployMode" value={filters.deployMode} />
              ) : null}
              {filters.skillKind ? (
                <input type="hidden" name="skillKind" value={filters.skillKind} />
              ) : null}
              {filters.hasDockerCompose != null ? (
                <input
                  type="hidden"
                  name="hasDockerCompose"
                  value={String(filters.hasDockerCompose)}
                />
              ) : null}
              {filters.sort ? <input type="hidden" name="sort" value={filters.sort} /> : null}
              {view === 'list' ? <input type="hidden" name="view" value="list" /> : null}
              <input
                type="search"
                name="q"
                defaultValue={filters.q ?? ''}
                placeholder="筛选仓库名、简介或主题标签…"
                aria-label="筛选仓库"
                className="h-9 flex-1 rounded-lg border border-hairline bg-card px-3 text-[13px] text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.02)] outline-none placeholder:text-ink-3 focus:border-foreground"
              />
              <button
                type="submit"
                className="h-9 shrink-0 rounded-lg border border-hairline bg-card px-3.5 text-[13px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
              >
                搜索
              </button>
            </form>

            <div className="flex flex-wrap items-center gap-1 rounded-lg bg-secondary p-[3px]" role="group" aria-label="排序方式">
              {(Object.entries(sorts).slice(0, 4) as [string, string][]).map(([key, label]) => {
                const active = (filters.sort ?? (catalog ? 'learnScore' : 'stars')) === key;
                return (
                  <Link
                    key={key}
                    href={reposHref({ ...filters, sort: key as typeof filters.sort, order: 'desc' })}
                    className={cn(
                      'rounded-[6px] px-2.5 py-1 text-[12px] font-medium whitespace-nowrap transition-all',
                      active
                        ? 'bg-card text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                        : 'text-muted-foreground hover:text-foreground',
                    )}
                  >
                    {label}
                  </Link>
                );
              })}
            </div>

            <div
              className="inline-flex gap-0.5 rounded-lg bg-secondary p-[3px]"
              role="group"
              aria-label="视图切换"
            >
              {[
                { key: 'grid', label: '卡片' },
                { key: 'list', label: '列表' },
              ].map((option) => (
                <Link
                  key={option.key}
                  href={reposHref({ ...filters, view: option.key }, page)}
                  aria-current={view === option.key ? 'page' : undefined}
                  className={cn(
                    'rounded-[6px] px-2.5 py-1 text-[12px] font-medium transition-all',
                    view === option.key
                      ? 'bg-card text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                      : 'text-muted-foreground hover:text-foreground',
                  )}
                >
                  {option.label}
                </Link>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-ink-3">
            <span>
              共匹配{' '}
              <strong className="font-mono font-medium tabular-nums text-foreground">
                {result.total.toLocaleString('zh-CN')}
              </strong>{' '}
              个仓库
            </span>
            {hasFilters ? (
              <Link href="/repos" className="font-medium text-muted-foreground hover:text-gold">
                清除筛选条件
              </Link>
            ) : null}
          </div>

          {result.items.length === 0 ? (
            <EmptyState
              title={outOfRange ? '该页没有数据' : hasFilters ? '没有符合当前条件的仓库' : '暂无仓库数据'}
              description={
                outOfRange
                  ? '当前页码超出总页数，可能筛选条件已经变化。'
                  : hasFilters
                    ? '可以放宽语言或 Docker Compose 限制，或换个关键词试试。'
                    : '等待采集任务完成后再浏览仓库。'
              }
              action={
                hasFilters || outOfRange ? (
                  <Link
                    href={outOfRange ? reposHref(filters, totalPages) : '/repos'}
                    className="inline-flex h-8 items-center rounded-lg border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground hover:bg-secondary"
                  >
                    {outOfRange ? '回到最后一页' : '清除筛选'}
                  </Link>
                ) : null
              }
            />
          ) : view === 'grid' ? (
            <div className="grid gap-[18px] sm:grid-cols-2">
              {result.items.map((repo) => (
                <RepoCard
                  key={repo.id}
                  repo={repo}
                  monthly={monthly}
                  authenticated={Boolean(me)}
                  favorite={favorites?.[repo.fullName] ?? { favorited: false }}
                />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-hairline-strong text-[12px] font-medium text-ink-3">
                    <th className="py-2.5 pl-1 pr-3 font-medium">仓库</th>
                    <th className="py-2.5 px-3 font-medium">语言</th>
                    <th className="py-2.5 px-3 text-right font-medium">Stars</th>
                    <th className="py-2.5 px-3 text-right font-medium">
                      {monthly ? '月增量' : '周增量'}
                    </th>
                    <th className="w-[116px] py-2.5 px-3 font-medium">许可</th>
                    <th className="w-[88px] py-2.5 pl-3 pr-1 text-right font-medium">对比</th>
                  </tr>
                </thead>
                <tbody>
                  {result.items.map((repo) => {
                    const delta = formatStarDelta(repo, monthly);
                    return (
                      <tr
                        key={repo.id}
                        className="content-auto-row border-b border-hairline transition-colors hover:bg-card/75"
                      >
                        <td className="min-w-[260px] py-3.5 pl-1 pr-3">
                          <div className="flex items-center gap-3">
                            <RepoLogo owner={repo.owner} size="sm" />
                            <div className="min-w-0">
                              <RepoIdent fullName={repo.fullName} size="md" />
                              <p className="mt-0.5 max-w-[390px] truncate text-[12.5px] text-muted-foreground">
                                {repoDescription(repo) || '暂无描述'}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td className="py-3.5 px-3 text-[12.5px] text-muted-foreground whitespace-nowrap">
                          {repo.language ? (
                            <span className="inline-flex items-center gap-1.5">
                              <span
                                aria-hidden
                                className="size-[7px] rounded-full"
                                style={{ backgroundColor: languageColor(repo.language) }}
                              />
                              {repo.language}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td className="py-3.5 px-3 text-right font-mono text-[13px] tabular-nums text-foreground">
                          {repo.stars >= 1000
                            ? `${(repo.stars / 1000).toFixed(1)}k`
                            : repo.stars}
                        </td>
                        <td className="py-3.5 px-3 text-right">
                          {delta ? (
                            <span className="chip-matte chip-green font-mono tabular-nums">
                              {delta}
                            </span>
                          ) : (
                            <span className="text-[12px] text-ink-3">—</span>
                          )}
                        </td>
                        <td className="py-3.5 px-3 font-mono text-[12px] text-muted-foreground whitespace-nowrap">
                          {repo.license || '—'}
                        </td>
                        <td className="py-3.5 pl-3 pr-1 text-right">
                          <CompareAddButton fullName={repo.fullName} compact />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {result.total > 0 ? (
            <nav
              className="mt-2 flex items-center justify-between gap-3 border-t border-hairline pt-4 text-[13px]"
              aria-label="分页"
            >
              <PageLink href={reposHref(filters, prevPage)} disabled={page <= 1}>
                <ArrowLeft className="size-3.5" aria-hidden />
                上一页
              </PageLink>
              <span className="font-mono text-[12px] tabular-nums text-ink-3">
                第 {Math.min(page, totalPages)} / {totalPages} 页
              </span>
              <PageLink href={reposHref(filters, page + 1)} disabled={page >= totalPages}>
                下一页
                <ArrowRight className="size-3.5" aria-hidden />
              </PageLink>
            </nav>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function PageLink({
  href,
  disabled,
  children,
}: {
  href: string;
  disabled: boolean;
  children: React.ReactNode;
}) {
  if (disabled) {
    return (
      <span
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline px-3 text-[12.5px] text-ink-3 opacity-50"
        aria-disabled
      >
        {children}
      </span>
    );
  }
  return (
    <Link
      href={href}
      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
    >
      {children}
    </Link>
  );
}
