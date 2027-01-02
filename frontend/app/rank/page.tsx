import Link from 'next/link';

import EmptyState from '@/components/empty-state';
import PageHeader from '@/components/page-header';
import RankRow from '@/components/rank-row';
import TagCloud, { type RankTag } from '@/components/rank/tag-cloud';
import { fetchMeta, fetchRank, type RankType } from '@/lib/api';
import { deltaNote, formatStarDelta } from '@/lib/labels';
import { hasCatalog } from '@/lib/repo-query';
import type { FacetItem, Repo } from '@/lib/types';
import { cn } from '@/lib/utils';

export const dynamic = 'force-dynamic';

type RankTab = { key: RankType; label: string; hint: string };

const CATALOG_TABS: RankTab[] = [
  { key: 'learn_agent', label: 'Agent 可学', hint: '按可学习度排序，优先推荐本地易跑通、结构清晰的 Agent 与 RAG 实战项目。' },
  { key: 'learn_backend', label: '后端可学', hint: '覆盖 Spring Boot、Go 微服务与工程规范，适合系统性阅读与毕设参考。' },
  { key: 'learn_fullstack', label: '全栈可学', hint: '前后端完整闭环、带 Docker Compose 编排的现代 Web 应用。' },
  { key: 'skill_hot', label: '热门 Skill', hint: '按综合增速排序的技能包、单技能、MCP Server 与编程工作流。' },
  { key: 'trending_weekly', label: '本周热榜', hint: '按近 7 天 Star 净增量展示前 20 名，包含近期前沿高星项目。' },
  { key: 'trending_monthly', label: '本月热榜', hint: '按近 30 天 Star 净增量展示前 30 名，包含近期前沿高星项目。' },
  { key: 'frontier', label: '前沿高星', hint: '2025 年以来创建、收录前 30 天有推送的高星爆款，按累计 Star 排序。' },
  { key: 'frontier_growth', label: '前沿增速', hint: '按近 7 天和 30 天的 Star 综合增速排序；快照不足的时段按仓龄估算。' },
];

const LEGACY_TABS: RankTab[] = [
  { key: 'total', label: '总星标榜', hint: '按累计 Star 数排序，观察长期价值项目。' },
  { key: 'active', label: '活跃综合榜', hint: '按活跃度评分排序：高 Star 且近期仍在推送的项目优先。' },
  { key: 'weekly', label: '本周活跃榜', hint: '近 7 天仍有代码推送的高 Star 项目。' },
  { key: 'monthly', label: '本月活跃榜', hint: '近 30 天仍在持续迭代的热门项目。' },
  { key: 'new', label: '新晋榜', hint: '按创建时间排序，发现刚出现的项目。' },
];

function legacyTab(type: string, catalog: boolean): RankTab | undefined {
  const tab = LEGACY_TABS.find((item) => item.key === type);
  if (!catalog || !tab) return tab;
  if (type === 'total') return { key: 'total', label: '项目总榜', hint: '按当前目录的默认榜单顺序展示。' };
  if (type === 'weekly' || type === 'monthly') {
    const weekly = type === 'weekly';
    return {
      key: type,
      label: weekly ? '周榜' : '月榜',
      hint: `优先参考近 ${weekly ? 7 : 30} 天 Star 增量，快照不足时可能参考估算值或活跃度。`,
    };
  }
  return tab;
}

function tabHref(type: RankType, language?: string, topic?: string): string {
  const qs = new URLSearchParams({ type });
  if (language) qs.set('language', language);
  if (topic) qs.set('topic', topic);
  return `/rank?${qs.toString()}`;
}

function buildTags(languages: FacetItem[], topics: FacetItem[]): RankTag[] {
  const languageNames = new Set(languages.map((item) => item.name.toLowerCase()));
  return [
    ...languages.map((item) => ({ ...item, kind: 'language' as const })),
    ...topics
      .filter((item) => !languageNames.has(item.name.toLowerCase()))
      .map((item) => ({ ...item, kind: 'topic' as const })),
  ].toSorted((a, b) => b.count - a.count || a.name.localeCompare(b.name));
}

export default async function RankPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [sp, meta] = await Promise.all([searchParams, fetchMeta()]);
  const rawType = typeof sp.type === 'string' ? sp.type : '';
  const catalog = hasCatalog(meta);
  const tabs = catalog ? CATALOG_TABS : LEGACY_TABS;
  let current = tabs.find((tab) => tab.key === rawType) ?? legacyTab(rawType, catalog) ?? tabs[0];
  const language = typeof sp.language === 'string' && sp.language ? sp.language : undefined;
  const topic = typeof sp.topic === 'string' && sp.topic ? sp.topic : undefined;

  const limit = current.key.startsWith('frontier') ? 100 : current.key === 'trending_weekly' ? 20 : 30;
  const shouldLoadFrontier = current.key.startsWith('trending_');

  // 并行拉取主榜单与榜外前沿高星，消除串行等待
  const [primaryResult, frontierList] = await Promise.all([
    fetchRank(current.key, language, limit, topic)
      .then((rows) => ({ ok: true as const, rows: rows.slice(0, limit) }))
      .catch(() => ({ ok: false as const, rows: [] as Repo[] })),
    shouldLoadFrontier ? fetchRank('frontier', language, 9, topic).catch(() => [] as Repo[]) : Promise.resolve([] as Repo[]),
  ]);

  let items = primaryResult.rows;
  let unavailable = !primaryResult.ok;
  if (unavailable) {
    items = current.key === 'total' ? [] : await fetchRank('total', language, 30, topic).catch(() => []);
    current = legacyTab('total', catalog) ?? LEGACY_TABS[0];
  }

  const type = current.key;
  const visibleTabs = tabs.some((tab) => tab.key === type) ? tabs : [...tabs, current];
  const monthly = type === 'trending_monthly' || type === 'monthly';
  const highlights =
    shouldLoadFrontier && !unavailable
      ? frontierList.filter(
          (repo) => repo.poolType === 'frontier' && !items.some((item) => item.id === repo.id),
        )
      : [];
  const note = deltaNote(items, undefined, meta.snapshotDate);
  const tags = buildTags(meta.languages, meta.topics);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="开源项目排行榜"
        description={
          catalog
            ? '按可学习度、Skill 热度与近期星标净增分类，支持按语言筛选并一键加入对比。'
            : '按 Star、近期活跃度与创建时间浏览仓库，可按语言或主题筛选。'
        }
        actions={
          meta.snapshotDate ? (
            <span className="text-[12.5px] text-ink-3">
              快照日期{' '}
              <strong className="font-mono font-medium text-foreground">{meta.snapshotDate}</strong>
            </span>
          ) : null
        }
      />

      {/* 下划线 Tab 栏 */}
      <div
        role="tablist"
        aria-label="榜单分类"
        className="flex items-center gap-1.5 overflow-x-auto border-b border-hairline"
      >
        {visibleTabs.map((tab) => {
          const active = tab.key === type;
          return (
            <Link
              key={tab.key}
              role="tab"
              aria-selected={active}
              href={tabHref(tab.key, language, topic)}
              className={cn(
                'relative shrink-0 whitespace-nowrap px-3 pb-3 pt-2 text-[13.5px] font-medium transition-colors',
                active ? 'text-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              {tab.label}
              {active ? (
                <span
                  aria-hidden
                  className="absolute bottom-[-1px] left-2 right-2 h-[2px] rounded-t-sm bg-foreground"
                />
              ) : null}
            </Link>
          );
        })}
      </div>

      {/* 榜单说明与语言/主题筛选 */}
      <div className="flex flex-col gap-4">
        <div className="text-[13px] leading-relaxed text-muted-foreground">
          {unavailable ? <p className="text-destructive">当前榜单暂不可用，已尝试加载总榜。</p> : null}
          <p>{current.hint}</p>
          {note ? <p className="mt-0.5 text-[12px] text-ink-3">{note}</p> : null}
        </div>
        <TagCloud
          tags={tags}
          type={type}
          selectedLanguage={language}
          selectedTopic={topic}
        />
      </div>

      {highlights.length > 0 ? (
        <aside className="surface-card flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[13.5px] font-semibold text-foreground">本期榜外 · 前沿高星</h2>
            <Link
              href={tabHref('frontier', language, topic)}
              className="text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
            >
              按累计 Star 查看 →
            </Link>
          </div>
          <div className="flex flex-wrap gap-2">
            {highlights.map((repo) => {
              const delta = formatStarDelta(repo, monthly);
              return (
                <Link
                  key={repo.id}
                  href={`/repos/${repo.fullName}`}
                  className="inline-flex flex-wrap items-center gap-2 rounded-lg bg-secondary px-3 py-1.5 text-[12px] transition-colors hover:bg-accent"
                >
                  <span translate="no" className="font-mono font-medium text-foreground">
                    {repo.fullName}
                  </span>
                  <span className="font-mono tabular-nums text-ink-3">
                    {repo.stars.toLocaleString('zh-CN')} ★
                  </span>
                  {delta ? (
                    <span className="font-mono text-success">
                      {delta}
                      {repo.deltaSource === 'estimated' ? '（估）' : ''}
                    </span>
                  ) : null}
                </Link>
              );
            })}
          </div>
        </aside>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          title="暂无上榜项目"
          description="该筛选条件下暂时没有上榜仓库，可清除语言或主题筛选后查看完整榜单。"
          action={
            language || topic ? (
              <Link
                href={tabHref(type)}
                className="inline-flex h-8 items-center rounded-lg border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground hover:bg-secondary"
              >
                清除筛选
              </Link>
            ) : null
          }
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-hairline-strong text-[12px] font-medium text-ink-3">
                <th className="w-12 py-2.5 pl-1.5 pr-3 font-medium">排名</th>
                <th className="py-2.5 px-3 font-medium">仓库</th>
                <th className="hidden w-[116px] py-2.5 px-3 font-medium md:table-cell">语言</th>
                <th className="hidden w-[118px] py-2.5 px-3 font-medium lg:table-cell">许可</th>
                <th className="w-[102px] py-2.5 px-3 text-right font-medium">累计 Star</th>
                <th className="w-[114px] py-2.5 px-3 text-right font-medium">
                  {monthly ? '近 30 天' : '近 7 天'}
                </th>
                <th className="w-[90px] py-2.5 pl-3 pr-1.5 text-right font-medium">对比</th>
              </tr>
            </thead>
            <tbody>
              {items.map((repo, index) => (
                <RankRow key={repo.id} repo={repo} rank={index + 1} monthly={monthly} />
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline pt-5 text-[12.5px] text-ink-3">
        <p>榜单依据公开 GitHub 数据生成。开始实战前，请查看仓库的运行说明、许可和维护情况。</p>
        <Link href="/chat?mode=match" className="font-medium text-muted-foreground transition-colors hover:text-gold">
          去 AI 对话匹配 →
        </Link>
      </div>
    </div>
  );
}
