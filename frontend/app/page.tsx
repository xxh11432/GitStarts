import Link from 'next/link';
import {
  ArrowUpRight,
  Boxes,
  Brain,
  ChartColumn,
  Database,
  Gamepad2,
  LayoutTemplate,
  Server,
  ShieldCheck,
  Smartphone,
  Terminal,
  Wrench,
  type LucideIcon,
} from 'lucide-react';

import ChatLauncher from '@/components/ChatLauncher';
import ExamplePrompts, { type ExamplePrompt } from '@/components/ExamplePrompts';
import RankRow from '@/components/rank-row';
import RepoCard from '@/components/repo-card';
import SampleDossier from '@/components/sample-dossier';
import SectionHeading from '@/components/section-heading';
import { fetchMeta, fetchRank, fetchRankOverview } from '@/lib/api';
import { deltaNote, TRACK_LABELS } from '@/lib/labels';
import type { RankOverview, Repo } from '@/lib/types';

export const dynamic = 'force-dynamic';

const examples: ExamplePrompt[] = [
  { label: 'Agent 与 RAG 入门', query: '推荐能在本地跑起来的 Agent 或 RAG 小项目，应该先读哪部分代码？' },
  { label: 'Spring Boot 或 Go 后端', query: '想练习登录鉴权和缓存，有哪些适合学生的 Spring Boot 或 Go 后端项目？' },
  { label: 'Docker Compose 全栈', query: '帮我找能用 Docker Compose 启动的全栈项目，适合作为毕业设计的起点。' },
  { label: 'Claude Code Skill 与 MCP', query: '有哪些辅助读代码的 Claude Code Skill 或 MCP Server？如何在本地使用？' },
];

const FLOW = [
  { index: '01', label: 'AI 对话', desc: '把模糊想法说清楚' },
  { index: '02', label: '仓库档案', desc: '核对许可与维护状态' },
  { index: '04', label: '语义匹配', desc: '把条件变成候选清单' },
  { index: '05', label: '深度对比', desc: '2–4 个候选逐项对照' },
];

const CATEGORY_ICONS: Record<string, LucideIcon> = {
  人工智能: Brain,
  前端: LayoutTemplate,
  后端: Server,
  数据科学: ChartColumn,
  数据库: Database,
  devops: Terminal,
  安全: ShieldCheck,
  移动开发: Smartphone,
  游戏: Gamepad2,
  开发工具: Wrench,
  其他: Boxes,
};

function Cards({ items }: { items: Repo[] }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((repo) => <RepoCard key={repo.id} repo={repo} />)}
    </div>
  );
}

function Highlights({ overview }: { overview: RankOverview }) {
  const groups = [
    { track: 'agent', items: overview.learnAgent },
    { track: 'backend', items: overview.learnBackend },
    { track: 'fullstack', items: overview.learnFullstack },
  ] as const;
  const weekly = overview.trendingWeekly.slice(0, 5);
  return (
    <>
      <section className="flex flex-col gap-5">
        <SectionHeading index="02" title="可学习项目精选" />
        <div className="grid gap-3 lg:grid-cols-3">
          {groups.map(({ track, items }) => (
            <div key={track} className="min-w-0 overflow-hidden rounded-xl border border-border bg-card">
              <div className="flex items-center justify-between border-b border-border px-3 py-2.5">
                <h3 className="text-sm font-medium">{TRACK_LABELS[track]}</h3>
                <Link href={`/rank?type=learn_${track}`} className="text-xs text-primary hover:underline">
                  查看榜单<span className="sr-only">（{TRACK_LABELS[track]}）</span>
                </Link>
              </div>
              {items.slice(0, 3).map((repo, index) => (
                <RankRow key={repo.id} repo={repo} rank={index + 1} compact />
              ))}
              {!items.length ? <p className="p-3 text-xs text-muted-foreground">暂无精选项目</p> : null}
            </div>
          ))}
        </div>
      </section>

      {overview.hotSkills.length > 0 ? (
        <section className="flex flex-col gap-5">
          <SectionHeading index="03" title="热门 Skill & MCP" href="/rank?type=skill_hot" actionLabel="查看榜单" />
          <Cards items={overview.hotSkills.slice(0, 6)} />
        </section>
      ) : null}

      {weekly.length > 0 ? (
        <section className="flex flex-col gap-3">
          <SectionHeading index="04" title="本周热榜风向标" href="/rank?type=trending_weekly" actionLabel="查看榜单" />
          <p className="text-xs leading-relaxed text-muted-foreground">
            {['近 7 天 Star 变化', deltaNote(weekly, overview.deltaMode, overview.snapshotDate)].filter(Boolean).join(' · ')}
          </p>
          <div className="overflow-hidden rounded-xl border border-border bg-card">
            {weekly.map((repo, index) => (
              <RankRow key={repo.id} repo={repo} rank={index + 1} compact />
            ))}
          </div>
        </section>
      ) : null}

      {overview.frontier?.length ? (
        <section className="flex flex-col gap-4">
          <SectionHeading index="05" title="前沿高星观察" href="/rank?type=frontier" actionLabel="查看榜单" />
          <p className="text-xs leading-relaxed text-muted-foreground">
            2025 年以来创建、收录前 30 天有推送的高星爆款，按累计 Star 排序。也可以
            <Link className="text-primary hover:underline" href="/rank?type=frontier_growth">按增速查看</Link>。
          </p>
          <Cards items={overview.frontier.slice(0, 6)} />
        </section>
      ) : null}
    </>
  );
}

export default async function HomePage() {
  const [overview, meta] = await Promise.all([
    fetchRankOverview(),
    fetchMeta().catch(() => null),
  ]);
  const fallback = overview ? [] : await fetchRank('total', undefined, 9).catch(() => []);

  return (
    <div className="flex flex-col gap-14 sm:gap-16">
      <section className="relative overflow-hidden rounded-xl border border-border bg-card">
        <div aria-hidden className="pointer-events-none absolute inset-0 bg-dots-soft opacity-70" />
        <div className="relative grid gap-10 px-5 py-10 sm:px-8 lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start lg:px-10 lg:py-14">
          <div className="stagger flex flex-col gap-6">
            <div className="flex items-center gap-3 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              <span className="inline-flex items-center gap-2 text-primary">
                <span aria-hidden className="size-1.5 bg-primary" />
                00 / Overview
              </span>
              <span aria-hidden className="h-px flex-1 bg-border" />
              <span className="hidden sm:inline">Open-source decision ledger</span>
            </div>

            <h1 className="max-w-2xl font-display text-display font-semibold text-foreground">
              有个想法，先问一句。
            </h1>
            <p className="max-w-xl text-body text-muted-foreground">
              想写第一个 Agent，还是在找全栈毕设选题？告诉 AI 你会的语言和本地环境，找几个能跑起来、读得懂的开源项目。
            </p>

            <ChatLauncher />
            <ExamplePrompts items={examples} />
          </div>

          <SampleDossier />
        </div>
      </section>

      {meta && meta.categories.length > 0 ? (
        <section className="flex flex-col gap-4">
          <SectionHeading index="01" title="浏览分类" href="/repos?pool=all" actionLabel="全部分类" />
          <div className="flex flex-wrap gap-2">
            {meta.categories.map((category) => {
              const Icon = CATEGORY_ICONS[category.slug] ?? Boxes;
              return (
                <Link
                  key={category.slug}
                  href={`/repos?category=${encodeURIComponent(category.slug)}`}
                  className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
                >
                  <Icon className="size-4 text-primary" aria-hidden />
                  {category.name}
                  <span className="font-mono text-[10px] tabular-nums text-muted-foreground">
                    {category.count}
                  </span>
                </Link>
              );
            })}
          </div>
        </section>
      ) : null}

      {overview ? <Highlights overview={overview} /> : fallback.length > 0 ? (
        <section className="flex flex-col gap-5">
          <SectionHeading index="02" title="热门开源项目" href="/rank?type=total" actionLabel="查看榜单" />
          <Cards items={fallback} />
        </section>
      ) : null}

      <section className="flex flex-col gap-5">
        <SectionHeading
          index="Flow"
          title="从一句话到可核对的候选"
          href="/chat"
          actionLabel="从第一步开始"
        />
        <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {FLOW.map((step) => (
            <li key={step.index} className="rounded-xl border border-border bg-card p-4">
              <span className="font-mono text-[10px] text-muted-foreground">{step.index}</span>
              <p className="mt-2 text-sm font-medium text-foreground">{step.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{step.desc}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="flex flex-wrap items-center justify-between gap-4 border-t border-border pt-6">
        <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
          下一步 · 把你的问题带进 01 AI 对话
        </p>
        <div className="flex items-center gap-4">
          <Link
            href="/repos"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            先逛仓库档案
            <ArrowUpRight className="size-4" aria-hidden />
          </Link>
          <Link
            href="/chat"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-primary transition-colors hover:text-primary/70"
          >
            打开 AI 对话
            <ArrowUpRight className="size-4" aria-hidden />
          </Link>
        </div>
      </section>
    </div>
  );
}
