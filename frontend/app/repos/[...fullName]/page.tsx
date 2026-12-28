import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Check } from 'lucide-react';

import CompareAddButton from '@/components/compare/CompareAddButton';
import EmptyState from '@/components/empty-state';
import FavoriteButton from '@/components/FavoriteButton';
import RepoBadges from '@/components/repo-badges';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import StarTrendChart from '@/components/repo/StarTrendChart';
import {
  fetchFavoriteStatus,
  fetchMe,
  fetchRepo,
  fetchRepoHistory,
  fetchRepoSummary,
  fetchSimilarRepos,
} from '@/lib/api';
import {
  formatStarDelta,
  originalDescription,
  platformLabel,
  POOL_LABELS,
  repoDescription,
  TRACK_LABELS,
} from '@/lib/labels';
import { readmeUrl } from '@/lib/readme-url';
import type { ReadmeSummary, Repo, RepoHistory } from '@/lib/types';

export const dynamic = 'force-dynamic';

interface PageProps {
  params: Promise<{ fullName: string[] }>;
}

const SETUP_SIGNALS = [
  ['hasDockerCompose', 'Docker Compose 编排'],
  ['hasDockerfile', 'Dockerfile 镜像定义'],
  ['hasEnvExample', '.env.example 环境模板'],
  ['hasManifest', '标准依赖清单'],
  ['hasTests', '自动化测试目录'],
  ['hasReadmeSetup', 'README 本地启动说明'],
] as const;

export default async function RepoDetailPage({ params }: PageProps) {
  const { fullName: segments } = await params;
  const fullName = segments.join('/');

  // 并行启动所有独立请求，避免 3 段串行瀑布流
  const repoPromise = fetchRepo(fullName);
  const mePromise = fetchMe();
  const readmePromise = fetchRepoSummary(fullName).catch(() => null as ReadmeSummary | null);
  const similarPromise = fetchSimilarRepos(fullName, 6).catch(() => [] as Repo[]);
  const historyPromise = fetchRepoHistory(fullName, 30).catch(() => null as RepoHistory | null);

  let repo: Repo;
  try {
    repo = await repoPromise;
  } catch {
    notFound();
  }

  const [me, readme, similar, history] = await Promise.all([
    mePromise,
    readmePromise,
    similarPromise,
    historyPromise,
  ]);
  const favorite = me ? await fetchFavoriteStatus(fullName).catch(() => null) : null;

  const updatedAt = formatDate(repo.pushedAt);
  const platform = platformLabel(repo.platform);
  const homepage = safeHttpUrl(repo.homepage);
  const description = repoDescription(repo);
  const original = originalDescription(repo);
  const weeklyDelta = formatStarDelta(repo, false);
  const askHref = `/chat?q=${encodeURIComponent(
    `帮我分析 ${repo.fullName} 的目录结构和本地运行要点，应该先读哪几个文件？`,
  )}`;

  return (
    <div className="flex flex-col">
      <nav aria-label="面包屑" className="mb-4 flex items-center gap-2 text-[13px] text-ink-3">
        <Link href="/repos" className="text-muted-foreground transition-colors hover:text-foreground">
          仓库库
        </Link>
        <span className="text-ink-4">/</span>
        <span translate="no" className="truncate font-mono text-foreground">
          {repo.fullName}
        </span>
      </nav>

      {repo.inCatalog === false ? (
        <p className="mb-5 rounded-xl bg-secondary px-4 py-3 text-[13px] text-muted-foreground">
          历史收录 ·{' '}
          {repo.legacyNote || '该项目已移出当前目录，仓库信息可能过时。你仍可管理收藏和备注。'}
        </p>
      ) : null}

      <header className="flex flex-wrap items-start justify-between gap-5 border-b border-hairline pb-6">
        <div className="flex min-w-0 flex-1 items-start gap-4 sm:gap-[18px]">
          <RepoLogo owner={repo.owner} size="xl" eager />
          <div className="min-w-0 flex-1">
            <div className="mb-2 flex flex-wrap items-center gap-1.5">
              {repo.poolType && POOL_LABELS[repo.poolType] ? (
                <span className="chip-matte">{POOL_LABELS[repo.poolType]}</span>
              ) : null}
              <RepoBadges repo={repo} />
              {repo.latestReleaseTag ? (
                <span className="chip-matte font-mono">{repo.latestReleaseTag}</span>
              ) : null}
            </div>
            <h1
              translate="no"
              className="break-all font-mono text-[24px] font-medium leading-[1.25] tracking-[-0.025em] text-foreground sm:text-[26px]"
            >
              <span className="font-normal text-ink-3">{repo.owner}</span>
              <span className="mx-1 text-ink-4">/</span>
              {repo.name}
            </h1>
            {description ? (
              <p className="mt-2.5 max-w-[740px] text-[15px] leading-relaxed text-foreground">
                {description}
              </p>
            ) : null}
            {original ? (
              <p className="mt-1 max-w-[740px] text-[13px] text-ink-3">{original}</p>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <CompareAddButton fullName={repo.fullName} />
          <FavoriteButton
            fullName={repo.fullName}
            authenticated={Boolean(me)}
            initialFavorited={Boolean(favorite?.favorited)}
            initialId={favorite?.id}
          />
          <Link
            href={askHref}
            className="inline-flex h-[32px] items-center rounded-lg border border-hairline bg-card px-3.5 text-[13px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
          >
            问 AI 读代码
          </Link>
          {homepage ? (
            <a
              href={homepage}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-[32px] items-center rounded-lg border border-hairline bg-card px-3.5 text-[13px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
            >
              项目主页 ↗
            </a>
          ) : null}
          <a
            href={`https://github.com/${repo.fullName}`}
            target="_blank"
            rel="noopener noreferrer"
            className="btn-obsidian inline-flex h-[32px] items-center rounded-lg px-3.5 text-[13px] font-medium"
          >
            GitHub ↗
          </a>
        </div>
      </header>

      <div className="mt-7 grid items-start gap-11 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0">
          <section className="border-b border-hairline pb-7">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="font-serif text-[20px] font-semibold text-foreground">README 核心摘要</h2>
              <a
                href={readmeUrl(repo.fullName, readme?.sourceUrl)}
                target="_blank"
                rel="noopener noreferrer"
                className="text-[13px] font-medium text-muted-foreground transition-colors hover:text-gold"
              >
                查看 GitHub 原文 ↗
              </a>
            </div>
            <p className="mt-3 text-[14.5px] leading-[1.8] text-muted-foreground">
              {readme?.summary || 'README 摘要暂不可用，可点击右上角链接查看 GitHub 原文。'}
            </p>
          </section>

          {repo.localSignals ? (
            <section className="border-b border-hairline py-7">
              <h2 className="font-serif text-[20px] font-semibold text-foreground">
                本地运行准备清单
              </h2>
              <p className="mt-1 text-[12.5px] text-ink-3">
                自动扫描仓库根目录与 README 章节生成，实际启动命令请以原文为准。
              </p>
              <dl className="mt-3.5 grid gap-x-8 sm:grid-cols-2">
                {SETUP_SIGNALS.map(([key, label]) => {
                  const val = repo.localSignals?.[key];
                  return (
                    <div
                      key={key}
                      className="flex items-center justify-between gap-3 border-b border-hairline py-2.5 text-[13.5px]"
                    >
                      <dt className="text-foreground">{label}</dt>
                      <dd
                        className={
                          val
                            ? 'inline-flex items-center gap-1 text-[12.5px] font-medium text-success'
                            : 'text-[12.5px] text-ink-4'
                        }
                      >
                        {val == null ? (
                          '未知'
                        ) : val ? (
                          <>
                            <Check className="size-3.5" aria-hidden />
                            已检测到
                          </>
                        ) : (
                          '未检测到'
                        )}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </section>
          ) : null}

          <section className="border-b border-hairline py-7">
            <StarTrendChart points={history?.points ?? []} />
          </section>

          <section className="pt-7">
            <div className="mb-3.5 flex items-baseline justify-between gap-3">
              <h2 className="font-serif text-[20px] font-semibold text-foreground">相似仓库</h2>
              <Link
                href="/repos"
                className="text-[13px] font-medium text-muted-foreground transition-colors hover:text-gold"
              >
                浏览全部 →
              </Link>
            </div>
            {similar.length === 0 ? (
              <EmptyState title="暂无相似仓库" description="索引完成后会基于分类与主题生成相似推荐。" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left">
                  <tbody>
                    {similar.map((item) => (
                      <tr
                        key={item.id}
                        className="content-auto-row border-b border-hairline last:border-b-0 hover:bg-card/75"
                      >
                        <td className="py-3 pr-3">
                          <div className="flex items-center gap-3">
                            <RepoLogo owner={item.owner} size="sm" />
                            <div className="min-w-0">
                              <RepoIdent fullName={item.fullName} size="md" />
                              <p className="mt-0.5 max-w-[420px] truncate text-[12.5px] text-muted-foreground">
                                {repoDescription(item) || '暂无描述'}
                              </p>
                            </div>
                          </div>
                        </td>
                        <td className="py-3 px-3 text-right font-mono text-[12.5px] tabular-nums text-muted-foreground whitespace-nowrap">
                          {item.stars >= 1000
                            ? `${(item.stars / 1000).toFixed(1)}k`
                            : item.stars}{' '}
                          ★
                        </td>
                        <td className="w-[88px] py-3 pl-2 text-right">
                          <CompareAddButton fullName={item.fullName} compact />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>

        <aside aria-label="仓库元数据" className="surface-card overflow-hidden lg:sticky lg:top-[84px]">
          <dl className="grid grid-cols-2 border-b border-hairline">
            <div className="border-b border-r border-hairline px-[18px] py-4">
              <dd className="font-mono text-[18px] font-medium tracking-[-0.02em] tabular-nums text-foreground">
                {repo.stars.toLocaleString('zh-CN')}
              </dd>
              <dt className="mt-0.5 text-[12px] text-ink-3">Stars</dt>
            </div>
            <div className="border-b border-hairline px-[18px] py-4">
              {weeklyDelta ? (
                <>
                  <dd className="font-mono text-[18px] font-medium tracking-[-0.02em] tabular-nums text-success">
                    {weeklyDelta.replace('/周', '')}
                  </dd>
                  <dt className="mt-0.5 text-[12px] text-ink-3">近 7 天净增</dt>
                </>
              ) : (
                <>
                  <dd className="font-mono text-[18px] font-medium tracking-[-0.02em] tabular-nums text-foreground">
                    {repo.watchers.toLocaleString('zh-CN')}
                  </dd>
                  <dt className="mt-0.5 text-[12px] text-ink-3">Watchers</dt>
                </>
              )}
            </div>
            <div className="border-r border-hairline px-[18px] py-4">
              <dd className="font-mono text-[18px] font-medium tracking-[-0.02em] tabular-nums text-foreground">
                {repo.forks.toLocaleString('zh-CN')}
              </dd>
              <dt className="mt-0.5 text-[12px] text-ink-3">Forks</dt>
            </div>
            <div className="px-[18px] py-4">
              <dd className="font-mono text-[18px] font-medium tracking-[-0.02em] tabular-nums text-foreground">
                {repo.openIssues.toLocaleString('zh-CN')}
              </dd>
              <dt className="mt-0.5 text-[12px] text-ink-3">Open Issues</dt>
            </div>
          </dl>

          <dl className="flex flex-col gap-2.5 px-[18px] py-4 text-[13px]">
            {repo.language ? <MetaRow label="主要语言" value={repo.language} /> : null}
            {repo.license ? <MetaRow label="开源许可" value={repo.license} mono /> : null}
            {repo.category ? <MetaRow label="所属分类" value={repo.category} /> : null}
            {repo.track && TRACK_LABELS[repo.track] ? (
              <MetaRow label="学习方向" value={TRACK_LABELS[repo.track]} />
            ) : null}
            {platform ? <MetaRow label="支持平台" value={platform} /> : null}
            {updatedAt ? <MetaRow label="最近推送" value={updatedAt} mono /> : null}
            {repo.defaultBranch ? <MetaRow label="默认分支" value={repo.defaultBranch} mono /> : null}
          </dl>

          {repo.topics.length > 0 ? (
            <div className="flex flex-wrap gap-1.5 border-t border-hairline px-[18px] pb-4 pt-3.5">
              {repo.topics.slice(0, 12).map((topic) => (
                <Link
                  key={topic}
                  href={`/repos?topic=${encodeURIComponent(topic)}`}
                  className="chip-matte font-mono text-[11px] transition-colors hover:text-foreground"
                >
                  #{topic}
                </Link>
              ))}
            </div>
          ) : null}
        </aside>
      </div>
    </div>
  );
}

function MetaRow({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-ink-3">{label}</dt>
      <dd className={mono ? 'text-right font-mono font-medium text-foreground' : 'text-right font-medium text-foreground'}>
        {value}
      </dd>
    </div>
  );
}

function formatDate(value?: string): string | null {
  if (!value) {
    return null;
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date.toISOString().slice(0, 10);
}

function safeHttpUrl(value?: string): string | null {
  const raw = value?.trim();
  if (!raw) {
    return null;
  }
  const candidate = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(raw) ? raw : `https://${raw}`;
  try {
    const url = new URL(candidate);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.toString() : null;
  } catch {
    return null;
  }
}
