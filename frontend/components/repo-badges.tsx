import {
  DELTA_SOURCE_LABELS,
  DEPLOY_MODE_LABELS,
  DIFFICULTY_LABELS,
  formatStarDelta,
  SKILL_KIND_LABELS,
} from '@/lib/labels';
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
      {badges.map((label) =>
        label ? (
          <span key={label} className="chip-matte">
            {label}
          </span>
        ) : null,
      )}
      {delta ? (
        <span
          title={repo.deltaSource && DELTA_SOURCE_LABELS[repo.deltaSource]}
          className="chip-matte chip-green font-mono tabular-nums"
        >
          {delta}
          {repo.deltaSource === 'estimated' ? (
            <span>
              估<span className="sr-only">算</span>
            </span>
          ) : null}
        </span>
      ) : null}
    </>
  );
}
