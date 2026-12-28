'use client';

import { useState } from 'react';
import Link from 'next/link';
import { Check, HelpCircle, X } from 'lucide-react';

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
import type { ConditionStatus, MatchCandidate } from '@/lib/match';

const STATUS_META: Record<
  ConditionStatus,
  { label: string; icon: typeof Check; chipClass: string }
> = {
  hit: { label: '满足', icon: Check, chipClass: 'chip-green' },
  miss: { label: '未满足', icon: X, chipClass: 'chip-red' },
  unknown: { label: '无法确认', icon: HelpCircle, chipClass: '' },
};

function formatCount(value?: number): string {
  if (value === undefined) {
    return '';
  }
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

function formatValue(value: string | number | boolean | string[]): string {
  return Array.isArray(value) ? value.join(' / ') : String(value);
}

export default function CandidateCard({
  candidate,
  ideaId,
  index,
  selectable = false,
  selected = false,
  onToggleSelect,
}: {
  candidate: MatchCandidate;
  ideaId?: number | null;
  index?: number;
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
        'surface-card content-auto-card overflow-hidden',
        selected && 'border-[color:var(--gold-ring)] shadow-[0_0_0_1px_var(--gold-ring),var(--shadow-card)]',
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-4 px-5 pb-[18px] pt-5 sm:px-[22px]">
        <div className="flex min-w-0 flex-1 items-start gap-3.5">
          {selectable ? (
            <input
              type="checkbox"
              checked={selected}
              onChange={() => onToggleSelect?.()}
              aria-label={`勾选 ${repo.fullName}`}
              className="mt-2.5 size-[15px] shrink-0 rounded accent-foreground"
            />
          ) : null}
          <RepoLogo owner={repo.owner} size="lg" />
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
              <RepoIdent fullName={repo.fullName} size="lg" />
              <span className="font-mono text-[12px] tabular-nums text-muted-foreground">
                {formatCount(repo.stars)} ★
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
                      className={cn('chip-matte', meta.chipClass)}
                    >
                      <Icon className="size-3" aria-hidden />
                      {condition.key}：{formatValue(condition.value)} · {meta.label}
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>
        </div>

        <div className="flex shrink-0 flex-col items-end gap-2.5">
          <div className="inline-flex items-baseline gap-1.5">
            <span className="text-[12px] text-ink-3">契合度</span>
            <strong className="font-serif text-[32px] font-semibold leading-none tabular-nums text-foreground">
              {fitPercent}
            </strong>
          </div>
          <FitMeter breakdown={candidate.breakdown} />
        </div>
      </div>

      {candidate.reasons.length > 0 || candidate.risks.length > 0 ? (
        <div className="grid gap-5 border-t border-hairline bg-secondary/35 px-5 py-4 sm:grid-cols-2 sm:px-[22px]">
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
                      § {item.section} · README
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
                  ? '收起 README 证据 ▲'
                  : `展开 README 证据（${candidate.evidence.length} 条）▼`}
              </button>
            </CollapsibleTrigger>
          ) : (
            <span className="text-[12.5px] text-ink-3">暂无引用片段</span>
          )}
          <div className="flex items-center gap-2">
            <CompareAddButton fullName={repo.fullName} ideaId={ideaId} />
            <Link
              href={`/repos/${repo.fullName}`}
              className="inline-flex h-[30px] items-center rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
            >
              查看详情
            </Link>
          </div>
        </div>
      </Collapsible>
    </article>
  );
}
