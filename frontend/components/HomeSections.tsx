import Link from 'next/link';

import CompareAddButton from '@/components/compare/CompareAddButton';
import RepoCard from '@/components/repo-card';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import SectionHeading from '@/components/section-heading';
import { fetchMeta, fetchRank, fetchRankOverview } from '@/lib/api';
import {
  deltaNote,
  DIFFICULTY_LABELS,
  formatStarDelta,
  languageColor,
  repoDescription,
} from '@/lib/labels';
import type { Repo } from '@/lib/types';

function formatStars(value?: number): string {
  if (!value) return '0';
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

function TrackColumn({
  title,
  href,
  items,
  isFirstCol,
  isLastCol,
}: {
  title: string;
  href: string;
  items: Repo[];
  isFirstCol?: boolean;
  isLastCol?: boolean;
}) {
  return (
    <div
      className={[
        'flex min-w-0 flex-col py-5 lg:py-6',
        isFirstCol ? 'lg:pl-0 lg:pr-6' : isLastCol ? 'lg:pl-6 lg:pr-0' : 'lg:px-6',
        !isLastCol ? 'border-b border-hairline lg:border-b-0 lg:border-r' : '',
      ].join(' ')}
    >
      <div className="mb-3 flex items-baseline justify-between gap-2">
        <h3 className="text-[13.5px] font-semibold tracking-[-0.01em] text-foreground">{title}</h3>
        <Link
          href={href}
          className="text-[12px] font-medium text-muted-foreground transition-colors hover:text-gold"
        >
          全部 →
        </Link>
      </div>
      {items.length > 0 ? (
        items.slice(0, 3).map((repo, idx) => (
          <div
            key={repo.id}
            className="flex items-start gap-3 rounded-lg px-2.5 py-3 -mx-2.5 transition-colors hover:bg-card hover:shadow-[0_1px_3px_rgba(0,0,0,0.03)]"
          >
            <span
              className={
                idx === 0
                  ? 'w-[18px] shrink-0 pt-0.5 font-serif text-[16px] italic text-gold'
                  : 'w-[18px] shrink-0 pt-0.5 font-serif text-[16px] italic text-ink-3'
              }
            >
              0{idx + 1}
            </span>
            <RepoLogo owner={repo.owner} size="sm" />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-2">
                <RepoIdent fullName={repo.fullName} size="sm" className="min-w-0 flex-1" />
                <span className="shrink-0 font-mono text-[11.5px] tabular-nums text-ink-3">
                  {formatStars(repo.stars)} ★
                </span>
              </div>
              <p className="mt-1 truncate text-[12.5px] text-muted-foreground">
                {repoDescription(repo) || '暂无描述'}
              </p>
              <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11.5px] text-ink-3">
                {repo.language ? (
                  <span className="inline-flex items-center gap-1">
                    <span
                      aria-hidden
                      className="size-[7px] rounded-full"
                      style={{ backgroundColor: languageColor(repo.language) }}
                    />
                    {repo.language}
                  </span>
                ) : null}
                {repo.difficulty ? <span>{DIFFICULTY_LABELS[repo.difficulty]}</span> : null}
                {repo.hasDockerCompose || repo.deployMode === 'docker-compose' ? (
                  <span className="text-success">Docker Compose</span>
                ) : null}
              </div>
            </div>
          </div>
        ))
      ) : (
        <p className="py-4 text-[13px] text-ink-3">暂无精选项目</p>
      )}
    </div>
  );
}

export function HomeSectionsSkeleton() {
  return (
    <div className="mt-11 flex flex-col gap-14 animate-pulse">
      <div className="h-12 border-y border-hairline" />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="h-64 rounded-xl bg-secondary/70" />
        <div className="h-64 rounded-xl bg-secondary/70" />
        <div className="h-64 rounded-xl bg-secondary/70" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="h-44 rounded-xl bg-secondary/70" />
        <div className="h-44 rounded-xl bg-secondary/70" />
        <div className="h-44 rounded-xl bg-secondary/70" />
      </div>
    </div>
  );
}

export default async function HomeSections() {
  const [overview, meta] = await Promise.all([
    fetchRankOverview(),
    fetchMeta().catch(() => null),
  ]);
  const fallback = overview ? [] : await fetchRank('total', undefined, 9).catch(() => []);
  const totalCount = meta?.categories?.reduce((sum, item) => sum + item.count, 0) ?? 0;
  const weekly = overview?.trendingWeekly.slice(0, 5) ?? [];

  return (
    <div className="flex flex-col">
      {/* 索引状态条（置于英雄区之下以便首屏立即可交互，流式展示真实统计） */}
      {totalCount > 0 || meta?.snapshotDate ? (
        <div className="mt-2 flex justify-center">
          <div className="inline-flex flex-wrap items-center justify-center gap-2 rounded-full border border-hairline bg-card px-3.5 py-1 text-[12px] text-muted-foreground shadow-[0_1px_2px_rgba(0,0,0,0.02)]">
            <span className="size-1.5 rounded-full bg-success" aria-hidden />
            {totalCount > 0 ? (
              <span>
                已索引{' '}
                <strong className="font-mono font-medium tabular-nums text-foreground">
                  {totalCount.toLocaleString('zh-CN')}
                </strong>{' '}
                个活跃仓库
              </span>
            ) : (
              <span>实时索引公开 GitHub 仓库</span>
            )}
            {meta?.snapshotDate ? (
              <>
                <span aria-hidden className="text-ink-4">
                  ·
                </span>
                <span>
                  快照更新于 <span className="font-mono text-foreground">{meta.snapshotDate}</span>
                </span>
              </>
            ) : null}
          </div>
        </div>
      ) : null}

      {/* 无边框分类索引条 */}
      {meta && meta.categories.length > 0 ? (
        <nav
          aria-label="按领域浏览"
          className="mt-10 flex items-center justify-between gap-6 overflow-x-auto border-y border-hairline py-3.5 [scrollbar-width:none]"
        >
          <div className="flex items-center gap-5 sm:gap-6">
            {meta.categories.map((category) => (
              <Link
                key={category.slug}
                href={`/repos?category=${encodeURIComponent(category.slug)}`}
                className="inline-flex shrink-0 items-baseline gap-1.5 whitespace-nowrap text-[13.5px] font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                {category.name}
                <span className="font-mono text-[11px] tabular-nums text-ink-4">
                  {category.count}
                </span>
              </Link>
            ))}
          </div>
          <Link
            href="/repos?pool=all"
            className="shrink-0 whitespace-nowrap text-[13px] font-medium text-muted-foreground transition-colors hover:text-gold"
          >
            全部仓库 →
          </Link>
        </nav>
      ) : null}

      {overview ? (
        <>
          {/* 开放式三栏可学习项目精选 */}
          <section className="mt-12 flex flex-col gap-5">
            <SectionHeading
              title="可学习项目精选"
              subtitle="优先收录具备本地运行条件、文档清晰且持续维护的实战仓库"
              href="/rank?type=learn_agent"
              actionLabel="完整可学榜单"
            />
            <div className="grid border-y border-hairline lg:grid-cols-3">
              <TrackColumn
                title="Agent 与 RAG 实战"
                href="/rank?type=learn_agent"
                items={overview.learnAgent}
                isFirstCol
              />
              <TrackColumn
                title="后端工程"
                href="/rank?type=learn_backend"
                items={overview.learnBackend}
              />
              <TrackColumn
                title="全栈应用"
                href="/rank?type=learn_fullstack"
                items={overview.learnFullstack}
                isLastCol
              />
            </div>
          </section>

          {/* 本周星标增速无竖线账本表 */}
          {weekly.length > 0 ? (
            <section className="mt-16 flex flex-col gap-5">
              <SectionHeading
                title="本周星标增速"
                subtitle={deltaNote(weekly, overview.deltaMode, overview.snapshotDate) || '按近 7 天 Star 净增量排序'}
                href="/rank?type=trending_weekly"
                actionLabel="查看完整榜单"
              />
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <thead>
                    <tr className="border-b border-hairline-strong text-[12px] font-medium text-ink-3">
                      <th className="w-11 py-2.5 pl-1.5 pr-3 font-medium">排名</th>
                      <th className="py-2.5 px-3 font-medium">仓库</th>
                      <th className="hidden w-[116px] py-2.5 px-3 font-medium md:table-cell">语言</th>
                      <th className="hidden w-[108px] py-2.5 px-3 font-medium md:table-cell">许可</th>
                      <th className="w-[100px] py-2.5 px-3 text-right font-medium">累计 Star</th>
                      <th className="w-[114px] py-2.5 px-3 text-right font-medium">近 7 天</th>
                      <th className="w-[88px] py-2.5 pl-3 pr-1.5 text-right font-medium">对比</th>
                    </tr>
                  </thead>
                  <tbody>
                    {weekly.map((repo, index) => {
                      const delta = formatStarDelta(repo, false);
                      return (
                        <tr
                          key={repo.id}
                          className="content-auto-row border-b border-hairline transition-colors hover:bg-card/75"
                        >
                          <td
                            className={
                              index === 0
                                ? 'py-3.5 pl-1.5 pr-3 font-serif text-[17px] italic text-gold'
                                : 'py-3.5 pl-1.5 pr-3 font-serif text-[17px] italic text-ink-3'
                            }
                          >
                            0{index + 1}
                          </td>
                          <td className="min-w-[260px] py-3.5 px-3">
                            <div className="flex items-center gap-3">
                              <RepoLogo owner={repo.owner} size="md" />
                              <div className="min-w-0">
                                <RepoIdent fullName={repo.fullName} size="md" />
                                <p className="mt-0.5 max-w-[440px] truncate text-[12.5px] text-muted-foreground">
                                  {repoDescription(repo) || '暂无描述'}
                                </p>
                              </div>
                            </div>
                          </td>
                          <td className="hidden py-3.5 px-3 text-[13px] text-muted-foreground md:table-cell">
                            {repo.language ? (
                              <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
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
                          <td className="hidden py-3.5 px-3 font-mono text-[12px] text-muted-foreground whitespace-nowrap md:table-cell">
                            {repo.license || '—'}
                          </td>
                          <td className="py-3.5 px-3 text-right font-mono text-[13px] tabular-nums text-foreground">
                            {repo.stars.toLocaleString('zh-CN')}
                          </td>
                          <td className="py-3.5 px-3 text-right">
                            {delta ? (
                              <span className="chip-matte chip-green font-mono tabular-nums">
                                {delta}
                                {repo.deltaSource === 'estimated' ? (
                                  <span>
                                    估<span className="sr-only">算</span>
                                  </span>
                                ) : null}
                              </span>
                            ) : (
                              <span className="text-[12px] text-ink-3">—</span>
                            )}
                          </td>
                          <td className="py-3.5 pl-3 pr-1.5 text-right">
                            <CompareAddButton fullName={repo.fullName} compact />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}

          {/* 热门 Skill 与 MCP */}
          {overview.hotSkills.length > 0 ? (
            <section className="mt-16 flex flex-col gap-5">
              <SectionHeading
                title="热门 Skill 与 MCP"
                subtitle="可直接接入 Claude Code、Cursor 等编程代理的工具与工作流"
                href="/rank?type=skill_hot"
                actionLabel="更多 Skill"
              />
              <div className="grid gap-[18px] sm:grid-cols-2 lg:grid-cols-3">
                {overview.hotSkills.slice(0, 6).map((repo) => (
                  <RepoCard key={repo.id} repo={repo} />
                ))}
              </div>
            </section>
          ) : null}

          {/* 前沿高星观察 */}
          {overview.frontier?.length ? (
            <section className="mt-16 flex flex-col gap-5">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <h2 className="font-serif text-[22px] font-semibold leading-[1.3] tracking-[-0.015em] text-foreground">
                    前沿高星观察
                  </h2>
                  <span className="text-[13px] text-ink-3">
                    2025 年以来创建、近期保持活跃的高星项目
                  </span>
                </div>
                <div className="flex items-center gap-4 text-[13px] font-medium">
                  <Link
                    href="/rank?type=frontier_growth"
                    className="text-muted-foreground transition-colors hover:text-gold"
                  >
                    按增速查看
                  </Link>
                  <Link
                    href="/rank?type=frontier"
                    className="text-muted-foreground transition-colors hover:text-gold"
                  >
                    前沿榜单 →
                  </Link>
                </div>
              </div>
              <div className="grid gap-[18px] sm:grid-cols-2 lg:grid-cols-3">
                {overview.frontier.slice(0, 6).map((repo) => (
                  <RepoCard key={repo.id} repo={repo} />
                ))}
              </div>
            </section>
          ) : null}
        </>
      ) : fallback.length > 0 ? (
        <section className="mt-14 flex flex-col gap-5">
          <SectionHeading title="热门开源项目" href="/rank?type=total" actionLabel="查看榜单" />
          <div className="grid gap-[18px] sm:grid-cols-2 lg:grid-cols-3">
            {fallback.map((repo) => (
              <RepoCard key={repo.id} repo={repo} />
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
