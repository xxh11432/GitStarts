import Link from 'next/link';
import { ArrowUpRight } from 'lucide-react';

import EmptyState from '@/components/empty-state';
import PageHeader from '@/components/page-header';
import RankRow from '@/components/rank-row';
import TagCloud, { type RankTag } from '@/components/rank/tag-cloud';
import { Button } from '@/components/ui/button';
import { fetchMeta, fetchRank, type RankType } from '@/lib/api';
import { deltaNote, formatStarDelta } from '@/lib/labels';
import { hasCatalog } from '@/lib/repo-query';
import type { FacetItem } from '@/lib/types';
import { cn } from '@/lib/utils';

export const dynamic = 'force-dynamic';

type RankTab = { key: RankType; label: string; hint: string };

const CATALOG_TABS: RankTab[] = [
  { key: 'learn_agent', label: 'Agent 可学', hint: '从 Agent、工具调用和 RAG 实战入手，按可学习度排序，同分时优先看增速和 Star 数。' },
  { key: 'learn_backend', label: '后端可学', hint: '按可学习度推荐后端项目，评分考虑本地运行条件、代码规模、文档和测试。' },
  { key: 'learn_fullstack', label: '全栈可学', hint: '按可学习度推荐前后端完整项目，可在详情页查看本地运行准备清单。' },
  { key: 'skill_hot', label: '热门 Skill', hint: '技能包、单技能、MCP 和编程工作流按综合增速排序，同分时优先看 Star 数。' },
  { key: 'trending_weekly', label: '本周热榜', hint: '按近 7 天 Star 增量展示前 20 名，包含 2025 年以来的前沿高星项目。' },
  { key: 'trending_monthly', label: '本月热榜', hint: '按近 30 天 Star 增量展示前 30 名，包含 2025 年以来的前沿高星项目。' },
  { key: 'frontier', label: '前沿高星', hint: '2025 年以来创建、收录前 30 天有推送的高星爆款，按累计 Star 排序，同分时优先看近 7 天净增量和最近推送。' },
  { key: 'frontier_growth', label: '前沿增速', hint: '按近 7 天和 30 天的 Star 综合增速排序。快照不足的时段按仓龄和累计 Star 估算。' },
];

const LEGACY_TABS: RankTab[] = [
  { key: 'total', label: '总星标榜', hint: '按累计 Star 数排序，观察长期价值项目。' },
  { key: 'active', label: '活跃综合榜', hint: '按活跃度评分排序：高 Star 且近期仍在推送的项目优先。' },
  { key: 'weekly', label: '本周活跃榜', hint: '近 7 天仍有代码推送的高 Star 项目。' },
  { key: 'monthly', label: '本月活跃榜', hint: '近 30 天仍在持续迭代的热门项目。' },
  { key: 'new', label: '新晋榜', hint: '按创建时间排序，发现刚出现的项目。' },
];

// V2 仍接受旧链接，但 total / weekly / monthly 可能已切换排序口径。
function legacyTab(type: string, catalog: boolean): RankTab | undefined {
  const tab = LEGACY_TABS.find((item) => item.key === type);
  if (!catalog || !tab) return tab;
  if (type === 'total') return { key: 'total', label: '项目总榜', hint: '按当前目录的默认榜单顺序展示。' };
  if (type === 'weekly' || type === 'monthly') {
    const weekly = type === 'weekly';
    return { key: type, label: weekly ? '周榜' : '月榜',
      hint: `优先参考近 ${weekly ? 7 : 30} 天 Star 增量，快照不足时可能参考估算值或活跃度。` };
  }
  return tab;
}

function tabHref(type: RankType, language?: string, topic?: string): string {
  const qs = new URLSearchParams({ type });
  if (language) {
    qs.set('language', language);
  }
  if (topic) {
    qs.set('topic', topic);
  }
  return `/rank?${qs.toString()}`;
}

/** 合并语言与主题标签；同名时保留语言标签，避免重复。 */
function buildTags(languages: FacetItem[], topics: FacetItem[]): RankTag[] {
  const languageNames = new Set(languages.map((item) => item.name.toLowerCase()));
  return [
    ...languages.map((item) => ({ ...item, kind: 'language' as const })),
    ...topics
      .filter((item) => !languageNames.has(item.name.toLowerCase()))
      .map((item) => ({ ...item, kind: 'topic' as const })),
  ].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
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

  let items;
  let unavailable = false;
  try {
    const limit = current.key.startsWith('frontier') ? 100 : current.key === 'trending_weekly' ? 20 : 30;
    items = (await fetchRank(current.key, language, limit, topic)).slice(0, limit);
  } catch {
    unavailable = true;
    items = current.key === 'total' ? [] : await fetchRank('total', language, 30, topic).catch(() => []);
    current = legacyTab('total', catalog) ?? LEGACY_TABS[0];
  }
  const type = current.key;
  const visibleTabs = tabs.some((tab) => tab.key === type) ? tabs : [...tabs, current];
  const monthly = type === 'trending_monthly' || type === 'monthly';
  // Keep the hot board strictly ordered by its own window. Show other high-star projects separately.
  const highlights = type.startsWith('trending_') && !unavailable
    ? (await fetchRank('frontier', language, 9, topic).catch(() => []))
      .filter((repo) => repo.poolType === 'frontier' && !items.some((item) => item.id === repo.id))
    : [];
  const note = deltaNote(items, undefined, meta.snapshotDate);
  const tags = buildTags(meta.languages, meta.topics);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        index="03"
        eyebrow="Leaderboards"
        title="开源项目排行榜"
        description={catalog ? '挑选适合本地实战的项目，发现热门 Skill 和 MCP。可按语言或主题缩小范围。' : '按 Star、近期活跃度与创建时间浏览仓库，可按语言或主题筛选。'}
        meta={
          <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
            {items.length} entries · updated from public GitHub metadata
          </p>
        }
        actions={
          <Button asChild variant="outline" size="sm" className="rounded-lg">
            <Link href={catalog ? '/repos?pool=all' : '/repos'}>
              浏览全部档案
              <ArrowUpRight className="size-3.5" data-icon="inline-end" />
            </Link>
          </Button>
        }
      />

      <section className="flex flex-wrap items-center gap-1.5 rounded-xl border border-border bg-card p-1.5">
        {visibleTabs.map((tab) => {
          const active = tab.key === type;
          return (
            <Link
              key={tab.key}
              href={tabHref(tab.key, language, topic)}
              aria-current={active ? 'page' : undefined}
              className={cn(
                'rounded-lg px-3 py-1.5 text-[13px] transition-colors',
                active
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground',
              )}
            >
              {tab.label}
            </Link>
          );
        })}
        <div className="w-full border-t border-border px-3 py-2 text-xs leading-relaxed text-muted-foreground">
          {unavailable ? <p>当前榜单暂不可用，已尝试加载总榜。</p> : null}
          <p>{current.hint}</p>
          {note ? <p>{note}</p> : null}
        </div>
      </section>

      <TagCloud
        tags={tags}
        type={type}
        selectedLanguage={language}
        selectedTopic={topic}
      />

      {highlights.length ? (
        <aside className="rounded-xl border border-border bg-card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">2025+ 高星爆款</h2>
            <Link href={tabHref('frontier', language, topic)} className="text-xs text-primary hover:underline">
              本期榜外 · 按累计 Star 查看
            </Link>
          </div>
          <div className="flex flex-wrap gap-2">
            {highlights.map((repo) => {
              const delta = formatStarDelta(repo, monthly);
              return (
                <Link key={repo.id} href={'/repos/' + repo.fullName}
                  className="flex flex-wrap items-center gap-2 rounded-lg bg-muted px-3 py-2 text-xs hover:bg-accent">
                  <span className="break-all font-medium">{repo.fullName}</span>
                  <span className="tabular-nums text-muted-foreground">{repo.stars.toLocaleString('zh-CN')} ★</span>
                  {delta ? <span className="text-primary">{delta}{repo.deltaSource === 'estimated' ? '（估）' : ''}</span> : null}
                </Link>
              );
            })}
          </div>
        </aside>
      ) : null}

      {items.length === 0 ? (
        <EmptyState
          title="暂无榜单数据"
          description="等待采集任务完成后，这里会出现按指标排序的仓库。"
          action={
            language || topic ? (
              <Button asChild variant="outline" size="sm" className="rounded-lg">
                <Link href={tabHref(type)}>清除筛选</Link>
              </Button>
            ) : null
          }
        />
      ) : (
        <section className="flex flex-col gap-2">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border pb-2">
            <h2 className="text-section font-semibold text-foreground">{current.label}</h2>
            <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              {language || topic ? (
                <span className="rounded-full border border-primary/30 bg-primary/10 px-1.5 py-0.5 text-primary">
                  {language || topic}
                </span>
              ) : null}
              <span>共 {items.length} 个项目</span>
            </div>
          </div>
          <div className="overflow-hidden rounded-xl border border-border bg-card">
            {items.map((repo, index) => (
              <RankRow key={repo.id} repo={repo} rank={index + 1} monthly={monthly} />
            ))}
          </div>
        </section>
      )}

      <section className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
        <p className="max-w-2xl text-[11px] leading-relaxed text-muted-foreground">
          榜单依据公开 GitHub 数据生成。开始实战前，请查看仓库的运行说明、许可和维护情况。
        </p>
        <Link
          href="/match"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary transition-colors hover:text-primary/70"
        >
          用需求找仓库
          <ArrowUpRight className="size-4" aria-hidden />
        </Link>
      </section>
    </div>
  );
}
