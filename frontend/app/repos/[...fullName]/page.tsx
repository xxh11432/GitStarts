import Link from 'next/link';
import { notFound } from 'next/navigation';
import { ArrowLeft, ArrowUpRight, ExternalLink } from 'lucide-react';

import FavoriteButton from '@/components/FavoriteButton';
import GithubMark from '@/components/github-mark';
import EmptyState from '@/components/empty-state';
import RepoBadges from '@/components/repo-badges';
import RepoRow from '@/components/repo-row';
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb';
import { Button } from '@/components/ui/button';
import { fetchFavoriteStatus, fetchMe, fetchRepo, fetchRepoSummary, fetchSimilarRepos } from '@/lib/api';
import { originalDescription, platformLabel, POOL_LABELS, repoDescription, TRACK_LABELS } from '@/lib/labels';
import { readmeUrl } from '@/lib/readme-url';
import type { ReadmeSummary, Repo } from '@/lib/types';

export const dynamic = 'force-dynamic';

interface PageProps {
  params: Promise<{ fullName: string[] }>;
}

export default async function RepoDetailPage({ params }: PageProps) {
  const { fullName: segments } = await params;
  const fullName = segments.join('/');

  let repo: Repo;
  try {
    repo = await fetchRepo(fullName);
  } catch {
    notFound();
  }

  const me = await fetchMe();
  const [readme, similar, favorite] = await Promise.all([
    fetchRepoSummary(fullName).catch(() => null as ReadmeSummary | null),
    fetchSimilarRepos(fullName, 6).catch(() => [] as Repo[]),
    me ? fetchFavoriteStatus(fullName).catch(() => null) : Promise.resolve(null),
  ]);

  const updatedAt = formatDate(repo.pushedAt);
  const platform = platformLabel(repo.platform);
  const homepage = safeHttpUrl(repo.homepage);
  const description = repoDescription(repo);
  const original = originalDescription(repo);

  return (
    <div className="flex flex-col gap-8">
      <Breadcrumb>
        <BreadcrumbList className="font-mono text-[10px] uppercase tracking-[0.12em]">
          <BreadcrumbItem>
            <BreadcrumbLink asChild>
              <Link href="/repos">仓库</Link>
            </BreadcrumbLink>
          </BreadcrumbItem>
          <BreadcrumbSeparator />
          <BreadcrumbItem>
            <BreadcrumbPage className="font-mono text-[10px] uppercase tracking-[0.12em]">
              {repo.fullName}
            </BreadcrumbPage>
          </BreadcrumbItem>
        </BreadcrumbList>
      </Breadcrumb>

      {repo.inCatalog === false ? (
        <p className="rounded-xl border border-border bg-muted px-4 py-3 text-sm text-muted-foreground">
          历史收录 · {repo.legacyNote || '该项目已移出当前目录，仓库信息可能过时。你仍可管理收藏和备注。'}
        </p>
      ) : null}

      <section className="flex flex-col gap-5 border-b border-border pb-6">
        <div className="flex flex-wrap items-center gap-1.5">
          <RepoBadges repo={repo} />
          {platform ? <Tag>{platform}</Tag> : null}
          {repo.category ? <Tag>{repo.category}</Tag> : null}
          {repo.license ? <Tag>{repo.license}</Tag> : null}
        </div>

        <div className="flex flex-col gap-2">
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-primary">
            Repository dossier
          </p>
          <h1 className="break-words font-display text-title font-semibold text-foreground">
            {repo.fullName}
          </h1>
          {description ? (
            <p className="max-w-3xl text-body leading-relaxed text-foreground">
              {description}
            </p>
          ) : null}
          {original ? (
            <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
              <span className="mr-2 font-medium">原文</span>{original}
            </p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button asChild size="sm" className="rounded-lg">
            <a href={`https://github.com/${repo.fullName}`} target="_blank" rel="noreferrer">
              <GithubMark className="size-3.5" />
              在 GitHub 查看
              <ExternalLink className="size-3" data-icon="inline-end" />
            </a>
          </Button>
          {homepage ? (
            <Button asChild variant="outline" size="sm" className="rounded-lg">
              <a href={homepage} target="_blank" rel="noreferrer">
                项目主页
                <ArrowUpRight className="size-3.5" data-icon="inline-end" />
              </a>
            </Button>
          ) : null}
          <FavoriteButton
            fullName={repo.fullName}
            authenticated={Boolean(me)}
            initialFavorited={Boolean(favorite?.favorited)}
            initialId={favorite?.id}
          />
          <Button asChild variant="ghost" size="sm" className="ml-auto rounded-lg text-muted-foreground">
            <Link href="/repos">
              <ArrowLeft className="size-3.5" data-icon="inline-start" />
              返回列表
            </Link>
          </Button>
        </div>
      </section>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-8">
          <section className="overflow-hidden rounded-xl border border-border bg-card">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2.5">
              <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-foreground">
                Brief / README 摘要
              </h2>
              <a
                href={readmeUrl(repo.fullName, readme?.sourceUrl)}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
              >
                查看原文 README
                <ArrowUpRight className="size-3" aria-hidden />
              </a>
            </div>
            <div className="px-4 py-4">
              {readme?.summary ? (
                <p className="max-w-3xl text-sm leading-relaxed text-foreground">{readme.summary}</p>
              ) : (
                <p className="text-sm text-muted-foreground">
                  README 摘要暂不可用，可点击右上角链接查看原文。
                </p>
              )}
            </div>
          </section>

          {repo.localSignals ? <SetupChecklist signals={repo.localSignals} /> : null}

          {repo.topics.length > 0 ? (
            <section className="flex flex-col gap-3">
              <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
                Topics / 标签
              </h2>
              <div className="flex flex-wrap gap-1.5">
                {repo.topics.slice(0, 12).map((topic) => (
                  <Link
                    key={topic}
                    href={`/repos?topic=${encodeURIComponent(topic)}`}
                    className="rounded-full border border-border bg-background px-2 py-1 font-mono text-[10px] text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
                  >
                    {topic}
                  </Link>
                ))}
              </div>
            </section>
          ) : null}

          <section className="flex flex-col gap-2">
            <div className="flex items-baseline justify-between gap-3 border-b border-border pb-3">
              <div className="flex items-baseline gap-3">
                <span className="font-mono text-[11px] text-muted-foreground">01</span>
                <h2 className="text-section font-semibold text-foreground">相关推荐</h2>
              </div>
              <Link
                href="/repos"
                className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground hover:text-primary"
              >
                浏览全部
              </Link>
            </div>
            {similar.length === 0 ? (
              <EmptyState title="暂无相关推荐" description="索引完成后会基于分类与主题生成相似仓库。" />
            ) : (
              <div className="rounded-xl border border-border bg-background px-4">
                {similar.map((item, index) => (
                  <RepoRow key={item.id} repo={item} index={String(index + 1).padStart(2, '0')} />
                ))}
              </div>
            )}
          </section>
        </div>

        <aside className="h-fit lg:sticky lg:top-20">
          <section className="overflow-hidden rounded-xl border border-border bg-card">
            <div className="border-b border-border px-4 py-2.5">
              <h2 className="font-mono text-[10px] uppercase tracking-[0.16em] text-foreground">
                Facts / 事实
              </h2>
            </div>
            <dl className="grid grid-cols-2 gap-px bg-border">
              <Fact label="Stars" value={repo.stars} />
              <Fact label="Forks" value={repo.forks} />
              <Fact label="Watchers" value={repo.watchers} />
              <Fact label="Open issues" value={repo.openIssues} />
            </dl>
            <dl className="flex flex-col gap-2.5 border-t border-border px-4 py-4 text-xs">
              {repo.poolType && POOL_LABELS[repo.poolType] ? <MetaRow label="项目类型" value={POOL_LABELS[repo.poolType]} /> : null}
              {repo.track && TRACK_LABELS[repo.track] ? <MetaRow label="学习方向" value={TRACK_LABELS[repo.track]} /> : null}
              {repo.language ? <MetaRow label="语言" value={repo.language} /> : null}
              {repo.license ? <MetaRow label="许可" value={repo.license} /> : null}
              {platform ? <MetaRow label="平台" value={platform} /> : null}
              {updatedAt ? <MetaRow label="最近更新" value={updatedAt} /> : null}
              {repo.defaultBranch ? <MetaRow label="默认分支" value={repo.defaultBranch} /> : null}
            </dl>
          </section>
        </aside>
      </div>
    </div>
  );
}

const SETUP_SIGNALS = [
  ['hasDockerCompose', 'Docker Compose'],
  ['hasDockerfile', 'Dockerfile'],
  ['hasEnvExample', '.env.example 等环境示例'],
  ['hasManifest', '依赖清单'],
  ['hasTests', '测试用例'],
  ['hasReadmeSetup', 'README 运行说明'],
] as const;

function SetupChecklist({ signals }: { signals: NonNullable<Repo['localSignals']> }) {
  return (
    <section className="rounded-xl border border-border bg-card p-4">
      <h2 className="text-sm font-medium text-foreground">本地运行准备清单</h2>
      <p className="mt-1 text-xs text-muted-foreground">以下为自动检测结果，具体依赖和启动命令请查看 README。</p>
      <dl className="mt-3 grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2">
        {SETUP_SIGNALS.map(([key, label]) => (
          <div key={key} className="flex justify-between gap-2 border-t border-border pt-2">
            <dt>{label}</dt>
            <dd className={signals[key] ? 'text-primary' : 'text-muted-foreground'}>
              {signals[key] == null ? '未知' : signals[key] ? '已检测到' : '未检测到'}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Tag({ children }: { children: React.ReactNode }) {
  return (
    <span className="rounded-full border border-border bg-background px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">
      {children}
    </span>
  );
}

function Fact({ label, value }: { label: string; value: number }) {
  return (
    <div className="bg-card px-4 py-4">
      <dd className="font-display text-xl font-semibold tabular-nums text-foreground">
        {value.toLocaleString('zh-CN')}
      </dd>
      <dt className="mt-1 font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground">
        {label}
      </dt>
    </div>
  );
}

function MetaRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="font-mono text-[10px] uppercase tracking-[0.1em] text-muted-foreground">{label}</dt>
      <dd className="text-right text-foreground">{value}</dd>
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

/**
 * 只接受 http(s) 首页链接：GitHub 数据不可信，避免 javascript:/data: 等协议被点击执行。
 */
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
