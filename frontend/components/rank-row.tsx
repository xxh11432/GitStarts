import CompareAddButton from '@/components/compare/CompareAddButton';
import RepoBadges from '@/components/repo-badges';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { formatStarDelta, languageColor, repoDescription } from '@/lib/labels';
import type { Repo } from '@/lib/types';

/**
 * 排行榜账本表行：桌面端对齐无竖线表格，移动端优雅换行。
 */
export default function RankRow({
  repo,
  rank,
  compact = false,
  monthly = false,
}: {
  repo: Repo;
  rank: number;
  compact?: boolean;
  monthly?: boolean;
}) {
  const delta = formatStarDelta(repo, monthly);
  const rankLabel = rank < 10 ? `0${rank}` : String(rank);

  if (compact) {
    return (
      <div className="content-auto-row flex items-start gap-3 border-b border-hairline px-3 py-2.5 last:border-b-0 transition-colors hover:bg-secondary/50">
        <span
          className={
            rank === 1
              ? 'w-5 shrink-0 pt-0.5 font-serif text-[16px] italic text-gold'
              : 'w-5 shrink-0 pt-0.5 font-serif text-[16px] italic text-ink-3'
          }
        >
          {rankLabel}
        </span>
        <RepoLogo owner={repo.owner} size="sm" />
        <div className="min-w-0 flex-1">
          <RepoIdent fullName={repo.fullName} size="sm" />
          <p className="mt-0.5 truncate text-[12px] text-muted-foreground">
            {repoDescription(repo) || '暂无描述'}
          </p>
        </div>
        <span className="shrink-0 font-mono text-[11.5px] tabular-nums text-ink-3">
          {repo.stars >= 1000 ? `${(repo.stars / 1000).toFixed(1)}k` : repo.stars} ★
        </span>
      </div>
    );
  }

  return (
    <tr className="content-auto-row border-b border-hairline transition-colors hover:bg-card/75">
      <td
        className={
          rank === 1
            ? 'w-12 py-3.5 pl-1.5 pr-3 font-serif text-[17px] italic text-gold'
            : 'w-12 py-3.5 pl-1.5 pr-3 font-serif text-[17px] italic text-ink-3'
        }
      >
        {rankLabel}
      </td>
      <td className="min-w-[270px] py-3.5 px-3">
        <div className="flex items-center gap-3">
          <RepoLogo owner={repo.owner} size="md" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <RepoIdent fullName={repo.fullName} size="md" />
              <RepoBadges repo={{ ...repo, starDelta7d: undefined, starDelta30d: undefined }} monthly={monthly} />
            </div>
            <p className="mt-1 max-w-[420px] truncate text-[12.5px] text-muted-foreground">
              {repoDescription(repo) || '暂无描述'}
            </p>
          </div>
        </div>
      </td>
      <td className="hidden w-[116px] py-3.5 px-3 text-[13px] text-muted-foreground whitespace-nowrap md:table-cell">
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
      <td className="hidden w-[118px] py-3.5 px-3 font-mono text-[12px] text-muted-foreground whitespace-nowrap lg:table-cell">
        {repo.license || '—'}
      </td>
      <td className="w-[102px] py-3.5 px-3 text-right font-mono text-[13px] tabular-nums text-foreground">
        {repo.stars.toLocaleString('zh-CN')}
      </td>
      <td className="w-[114px] py-3.5 px-3 text-right whitespace-nowrap">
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
      <td className="w-[90px] py-3.5 pl-3 pr-1.5 text-right">
        <CompareAddButton fullName={repo.fullName} compact />
      </td>
    </tr>
  );
}
