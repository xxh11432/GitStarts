import CompareAddButton from '@/components/compare/CompareAddButton';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { languageColor, repoDescription } from '@/lib/labels';
import type { ChatRepo } from '@/lib/chat';
import { Star } from 'lucide-react';

function formatCount(value?: number): string {
  if (value === undefined) {
    return '';
  }
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

export default function RepoMiniCard({ repo }: { repo: ChatRepo }) {
  const isWebSupplement = repo.source === 'web' || repo.indexed === false;
  const description = repoDescription(repo);
  const owner = repo.fullName.includes('/') ? repo.fullName.split('/')[0] : repo.fullName;

  return (
    <article className="surface-card flex flex-col px-4 py-3.5">
      <div className="flex items-start gap-2.5">
        <RepoLogo owner={owner} size="sm" />
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <RepoIdent
              fullName={repo.fullName}
              size="sm"
              external={isWebSupplement}
              className="min-w-0 flex-1"
            />
            {repo.stars !== undefined ? (
              <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[11.5px] tabular-nums text-muted-foreground">
                <Star className="size-3 fill-gold-bright text-gold-bright" aria-hidden />
                {formatCount(repo.stars)}
              </span>
            ) : null}
          </div>
          {description ? (
            <p className="mt-1 truncate text-[12.5px] text-muted-foreground">{description}</p>
          ) : null}
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between gap-2 border-t border-hairline pt-2.5 text-[11.5px] text-ink-3">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {isWebSupplement ? (
            <span className="chip-matte chip-gold text-[11px]">联网补充 · 未入库</span>
          ) : null}
          {repo.language ? (
            <span className="inline-flex items-center gap-1">
              <span
                aria-hidden
                className="size-[6.5px] rounded-full"
                style={{ backgroundColor: languageColor(repo.language) }}
              />
              {repo.language}
            </span>
          ) : null}
          {repo.license ? <span className="font-mono">{repo.license}</span> : null}
        </div>
        {!isWebSupplement ? <CompareAddButton fullName={repo.fullName} compact /> : null}
      </div>
    </article>
  );
}
