'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Check, HelpCircle, X } from 'lucide-react';

import { conditionLabel } from './ConditionEditor';
import CompareAddButton from '@/components/compare/CompareAddButton';
import FitMeter from '@/components/fit-meter';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible';
import { cn } from '@/lib/utils';
import { repoDescription } from '@/lib/labels';
import type { ConditionStatus, MatchCandidate } from '@match';

const STATUS_META: Record<
  ConditionStatus,
  { label: string; icon: typeof Check; chipClass: string }
> = {
  hit: { label: '满足', icon: Check, chipClass: 'chip-green' },
  miss: { label: '不满足', icon: X, chipClass: 'chip-red' },
  unknown: { label: '无法确认', icon: HelpCircle, chipClass: '' },
};

function formatCount(value?: number): string {
  if (value === undefined) {
    return '';
  }
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

export default function CandidateCard({
  candidate,
  ideaId,
  index,
  example = false,
  selectable = false,
  selected = false,
  onToggleSelect,
}: {
  candidate: MatchCandidate;
  ideaId?: number | null;
  index?: number;
  example?: boolean;
  selectable?: boolean;
  selected?: boolean;
  onToggleSelect?: () => void;
}) {
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const { repo } = candidate;
  const description = repoDescription(repo);
  const fitPercent = Math.round(candidate.fit * 100);
  const rank = (index ?? 0) + 1;

  return (
    <article
      className={cn(
        'surface-card flex min-w-0 flex-col overflow-hidden [overflow-wrap:anywhere]',
        selected && 'border-[color:var(--gold-ring)] shadow-[0_0_0_1px_var(--gold-ring),var(--shadow-card)]',
      )}
    >
      <div className="flex flex-1 flex-col gap-4 p-4">
        <div className="flex min-w-0 items-start gap-2.5">
          {selectable ? (
            <input
              type="checkbox"
              checked={selected}
              onChange={() => onToggleSelect?.()}
              aria-label={`勾选 ${repo.fullName}`}
              className="mt-2.5 size-[15px] shrink-0 rounded accent-foreground"
            />
          ) : null}
          <RepoLogo owner={repo.owner} size="sm" offline={example} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
              <span
                className={
                  rank === 1
                    ? 'font-serif text-[16px] italic text-gold'
                    : 'font-serif text-[16px] italic text-ink-3'
                }
              >
                {rank < 10 ? `0${rank}` : rank}
              </span>
              <RepoIdent fullName={repo.fullName} size="lg" external={example} />
              <span className="font-mono text-[12px] tabular-nums text-muted-foreground">
                {example && '示例 · '}{formatCount(repo.stars)} ★
              </span>
              {repo.language || repo.license ? (
                <span className="font-mono text-[12px] text-ink-3">
                  {[repo.language, repo.license].filter(Boolean).join(' · ')}
                </span>
              ) : null}
            </div>
            {description ? (
              <p className="mt-1.5 text-[13.5px] leading-relaxed text-muted-foreground">
                {description}
              </p>
            ) : null}
            {candidate.conditions.length > 0 ? (
              <ul className="mt-3 flex flex-wrap gap-1.5">
                {candidate.conditions.map((condition, conditionIndex) => {
                  const meta = STATUS_META[condition.status];
                  const Icon = meta.icon;
                  return (
                    <li
                      key={`${condition.key}-${conditionIndex}`}
                      className={cn('chip-matte max-w-full whitespace-normal', meta.chipClass)}
                    >
                      <Icon className="size-3 shrink-0" aria-hidden />
                      {conditionLabel(condition)} · {meta.label}
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        </div>

        <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-baseline gap-1.5">
            <span className="text-[12px] text-ink-3">契合度</span>
            <strong className="font-serif text-[24px] font-semibold leading-none tabular-nums text-foreground">
              {fitPercent}
            </strong>
          </div>
          <FitMeter breakdown={candidate.breakdown} />
        </div>
      </div>

      {candidate.reasons.length > 0 || candidate.risks.length > 0 ? (
        <div className="grid grid-cols-2 gap-3 border-t border-hairline bg-secondary/35 p-4">
          <div>
            <h3 className="mb-1.5 text-[12px] font-semibold text-foreground">推荐理由</h3>
            {candidate.reasons.length > 0 ? (
              <ul className="flex flex-col gap-1.5 text-[13px] leading-relaxed text-muted-foreground">
                {candidate.reasons.map((reason) => (
                  <li key={reason}>· {reason}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[12.5px] text-ink-3">基于语义相关性召回</p>
            )}
          </div>
          <div>
            <h3 className="mb-1.5 text-[12px] font-semibold text-foreground">风险与待确认</h3>
            {candidate.risks.length > 0 ? (
              <ul className="flex flex-col gap-1.5 text-[13px] leading-relaxed text-muted-foreground">
                {candidate.risks.map((risk) => (
                  <li key={risk}>
                    <span className="text-destructive">·</span> {risk}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[12.5px] text-ink-3">暂未检测到明显风险，仍请人工核对 LICENSE</p>
            )}
          </div>
        </div>
      ) : null}

      <Collapsible open={evidenceOpen} onOpenChange={setEvidenceOpen}>
        {candidate.evidence.length > 0 ? (
          <CollapsibleContent>
            <div className="flex flex-col gap-2.5 border-t border-hairline bg-secondary/70 px-5 py-3.5 sm:px-[22px]">
              {candidate.evidence.map((item, evidenceIndex) => (
                <article
                  key={`${item.section}-${evidenceIndex}`}
                  className="rounded-lg border border-hairline bg-card px-3.5 py-3 text-[12.5px]"
                >
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="font-mono text-[11.5px] text-ink-3">
                      § {item.section} · {example ? '离线演示' : 'README'}
                    </span>
                    {item.sourceUrl ? (
                      <a
                        href={item.sourceUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[12px] font-medium text-muted-foreground transition-colors hover:text-gold"
                      >
                        查看原文 ↗
                      </a>
                    ) : null}
                  </div>
                  <p className="whitespace-pre-wrap leading-relaxed text-muted-foreground">
                    {item.snippet}
                  </p>
                </article>
              ))}
            </div>
          </CollapsibleContent>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline px-5 py-2.5 sm:px-[22px]">
          {candidate.evidence.length > 0 ? (
            <CollapsibleTrigger asChild>
              <button
                type="button"
                className="text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
              >
                {evidenceOpen
                  ? '收起摘要 ▲'
                  : example ? '展开示例 README 摘要 ▼' : `展开 README 证据（${candidate.evidence.length} 条）▼`}
              </button>
            </CollapsibleTrigger>
          ) : (
            <span className="text-[12.5px] text-ink-3">暂无引用片段</span>
          )}
          <div className="flex items-center gap-2">
            <CompareAddButton fullName={repo.fullName} ideaId={ideaId} />
            {!example && <Link
              href={`/repos/${repo.fullName}`}
              className="inline-flex h-[30px] items-center rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
            >
              查看详情
            </Link>}
          </div>
        </div>
      </Collapsible>
    </article>
  );
}
