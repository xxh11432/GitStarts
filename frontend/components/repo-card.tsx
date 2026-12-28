import { Star } from 'lucide-react';

import CompareAddButton from '@/components/compare/CompareAddButton';
import RepoBadges from '@/components/repo-badges';
import RepoBookmarkButton from '@/components/repo-bookmark';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { languageColor, repoDescription } from '@/lib/labels';
import type { Repo } from '@/lib/types';
import { formatRelativeTime } from '@/lib/utils';

function formatCount(value?: number): string {
  if (!value) {
    return '0';
  }
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

export default function RepoCard({
  repo,
  monthly = false,
  authenticated = false,
  favorite,
}: {
  repo: Repo;
  monthly?: boolean;
  authenticated?: boolean;
  favorite?: { favorited: boolean; id?: number };
}) {
  const updated = formatRelativeTime(repo.pushedAt);

  return (
    <article className="surface-card surface-card-hover content-auto-card flex h-full flex-col px-5 pb-4 pt-[18px]">
      <div className="flex-1">
        <div className="flex items-start gap-3">
          <RepoLogo owner={repo.owner} size="md" />
          <div className="min-w-0 flex-1">
            <div className="flex items-start justify-between gap-2.5">
              <RepoIdent fullName={repo.fullName} size="md" className="min-w-0 flex-1" />
              <span
                className="inline-flex shrink-0 items-center gap-1 font-mono text-[12px] font-medium tabular-nums text-muted-foreground"
                title="累计 Star"
              >
                <Star className="size-3 fill-gold-bright text-gold-bright" aria-hidden />
                {formatCount(repo.stars)}
              </span>
            </div>
            <p className="mt-1.5 line-clamp-2 min-h-[42px] text-[13px] leading-[1.6] text-muted-foreground">
              {repoDescription(repo) || '暂无描述'}
            </p>
          </div>
        </div>

        <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
          <RepoBadges repo={repo} monthly={monthly} />
          {!repo.difficulty && !repo.deployMode && !repo.skillKind && repo.latestReleaseTag ? (
            <span
              title={repo.latestReleaseAt ? `发布于 ${repo.latestReleaseAt.slice(0, 10)}` : undefined}
              className="chip-matte font-mono"
            >
              {repo.latestReleaseTag}
            </span>
          ) : null}
        </div>
      </div>

      <div className="mt-3.5 flex items-center justify-between gap-2 border-t border-hairline pt-3 text-[11.5px] text-ink-3">
        <div className="flex min-w-0 items-center gap-2.5 overflow-hidden whitespace-nowrap">
          {repo.language ? (
            <span className="inline-flex shrink-0 items-center gap-1.5">
              <span
                aria-hidden
                className="size-[7px] shrink-0 rounded-full"
                style={{ backgroundColor: languageColor(repo.language) }}
              />
              {repo.language}
            </span>
          ) : null}
          {repo.license ? <span className="shrink-0 font-mono">{repo.license}</span> : null}
          {updated ? <span className="truncate font-mono">{updated}</span> : null}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {favorite ? (
            <RepoBookmarkButton
              fullName={repo.fullName}
              authenticated={authenticated}
              initialFavorited={favorite.favorited}
              initialId={favorite.id}
            />
          ) : null}
          <CompareAddButton fullName={repo.fullName} compact />
        </div>
      </div>
    </article>
  );
}
