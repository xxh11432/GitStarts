import CompareAddButton from '@/components/compare/CompareAddButton';
import RepoBadges from '@/components/repo-badges';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { languageColor, repoDescription } from '@/lib/labels';
import type { Repo } from '@/lib/types';

function formatCount(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n);
}

export default function RepoRow({
  repo,
  index,
  monthly,
}: {
  repo: Repo;
  index?: string;
  monthly?: boolean;
}) {
  const description = repoDescription(repo);

  return (
    <article className="content-auto-row flex items-center gap-3.5 border-b border-hairline py-3.5 last:border-b-0">
      {index ? (
        <span className="w-6 shrink-0 font-serif text-[16px] italic text-ink-3">{index}</span>
      ) : null}
      <RepoLogo owner={repo.owner} size="sm" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <RepoIdent fullName={repo.fullName} size="md" />
          <RepoBadges repo={repo} monthly={monthly} />
        </div>
        {description ? (
          <p className="mt-1 truncate text-[12.5px] text-muted-foreground">{description}</p>
        ) : null}
      </div>
      <div className="hidden shrink-0 items-center gap-4 text-[12.5px] text-muted-foreground sm:flex">
        {repo.language ? (
          <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
            <span
              aria-hidden
              className="size-[7px] rounded-full"
              style={{ backgroundColor: languageColor(repo.language) }}
            />
            {repo.language}
          </span>
        ) : null}
        <span className="w-[62px] text-right font-mono tabular-nums text-foreground">
          {formatCount(repo.stars)} ★
        </span>
      </div>
      <CompareAddButton fullName={repo.fullName} compact />
    </article>
  );
}
