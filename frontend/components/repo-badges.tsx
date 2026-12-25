import { DELTA_SOURCE_LABELS, DEPLOY_MODE_LABELS, DIFFICULTY_LABELS, formatStarDelta, SKILL_KIND_LABELS } from '@/lib/labels';
import type { Repo } from '@/lib/types';

export default function RepoBadges({ repo, monthly = false }: { repo: Repo; monthly?: boolean }) {
  const delta = formatStarDelta(repo, monthly);
  const badges = [
    repo.difficulty && DIFFICULTY_LABELS[repo.difficulty],
    repo.deployMode && DEPLOY_MODE_LABELS[repo.deployMode],
    repo.skillKind && SKILL_KIND_LABELS[repo.skillKind],
  ];

  return (
    <>
      {badges.map((label) => label ? (
        <span key={label} className="rounded-full bg-muted px-2 py-0.5 text-[11px] normal-case tracking-normal text-foreground">
          {label}
        </span>
      ) : null)}
      {delta ? (
        <span
          title={repo.deltaSource && DELTA_SOURCE_LABELS[repo.deltaSource]}
          className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 font-mono text-[11px] tabular-nums tracking-normal text-primary"
        >
          {delta}
          {repo.deltaSource === 'estimated' ? <span>估<span className="sr-only">算</span></span> : null}
        </span>
      ) : null}
    </>
  );
}
