'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';

import CandidateCard from '@match/CandidateCard';
import ConditionEditor, { conditionLabel } from '@match/ConditionEditor';
import { BASKET_CHANGE_EVENT, BASKET_LIMIT, addReposToBasket, compareHref, readBasket } from '@/lib/compare-basket';
import type { Requirement } from '@match';
import type { MatchTurn } from '@/lib/turns';

const stages = [
  { key: 'filtering', label: '抽取条件' },
  { key: 'retrieving', label: '召回候选' },
  { key: 'reranking', label: '精排打分' },
];

export default function MatchTurnPanel({
  turn, busy, example, login, onRun,
}: {
  turn: MatchTurn;
  busy: boolean;
  example: boolean;
  login: string;
  onRun: (draft?: Requirement) => Promise<boolean>;
}) {
  const router = useRouter();
  const [draft, setDraft] = useState<Requirement | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [basket, setBasket] = useState<string[]>([]);
  const { requirement, candidates, ideaId, done, stage } = turn;
  const active = stages.findIndex((item) => item.key === stage);
  const targets = selected.length ? selected : basket;

  useEffect(() => {
    const sync = () => setBasket(readBasket());
    sync();
    window.addEventListener(BASKET_CHANGE_EVENT, sync);
    return () => window.removeEventListener(BASKET_CHANGE_EVENT, sync);
  }, []);

  const toggle = (name: string) => {
    if (selected.includes(name)) setSelected(selected.filter((item) => item !== name));
    else if (selected.length < BASKET_LIMIT) setSelected([...selected, name]);
    else toast('一次最多勾选 4 个候选');
  };

  const apply = async () => {
    if (await onRun(draft ?? undefined)) {
      setDraft(null);
      setSelected([]);
    }
  };

  return (
    <section aria-label="精准匹配" className="flex min-w-0 flex-col gap-3 text-[12.5px]">
      {stage ? (
        <ol aria-label="匹配进度" className="grid grid-cols-3 gap-2">
          {stages.map(({ key, label }, index) => (
            <li key={key} aria-current={stage === key ? 'step' : undefined}
              className={index <= active ? 'text-foreground' : 'text-ink-3'}>
              <div className={`mb-1.5 h-1 rounded-full ${
                index === active ? 'animate-pulse bg-gold-bright' : index < active ? 'bg-success' : 'bg-secondary'
              }`} />
              {label}
            </li>
          ))}
        </ol>
      ) : done ? (
        <p className="text-muted-foreground">
          {example ? '中文知识库示例 · 未核验仓库原文' : `已核验条件 · ${done.tookMs} ms${done.cached ? ' · 命中缓存' : ''}`}
          {' · '}{done.total} 个候选
        </p>
      ) : null}

      {requirement && (
        <div className="flex flex-wrap items-center gap-2">
          {(['must', 'should'] as const).map((field) =>
            requirement[field].filter((item) => item.enabled !== false).map((item, index) => (
              <span key={`${field}-${index}`} className="rounded-lg bg-secondary px-2.5 py-1 [overflow-wrap:anywhere]">
                {field === 'must' ? '硬条件' : '偏好'} · {conditionLabel(item)}
                {example && (item.weight ?? 1) > 1 ? ` ×${item.weight}` : ''}
              </span>
            )),
          )}
          {requirement.exclude.map((word, i) => (
            <span key={i} className="rounded-lg bg-secondary px-2.5 py-1 break-all">排除 · {word}</span>
          ))}
          <button
            type="button" disabled={busy} aria-expanded={Boolean(draft)}
            onClick={() => setDraft(draft ? null : requirement)}
            className="rounded-full border border-hairline bg-card px-3 py-1.5 font-medium hover:bg-secondary disabled:opacity-50"
          >
            {draft ? '取消调整' : '调整条件重排'}
          </button>
        </div>
      )}

      {draft && (
        <ConditionEditor
          requirement={draft} onChange={setDraft} onApply={apply} disabled={busy} example={example}
        />
      )}

      {turn.error && (
        <p role="alert" className="rounded-lg bg-secondary p-3">
          {turn.unauthorized ? (
            <>登录已过期，当前选择仍保留。<a className="text-gold underline" href={login}>登录 GitHub</a></>
          ) : turn.error}
          <button type="button" disabled={busy} className="ml-3 underline" onClick={apply}>重试</button>
        </p>
      )}

      {candidates.length ? (
        <>
          <div className="sticky top-0 z-10 flex flex-wrap items-center gap-2 rounded-xl border border-hairline bg-card p-2 shadow-sm">
            <span className="mr-auto pl-1 text-muted-foreground" role="status">
              已选 {selected.length}/{BASKET_LIMIT}{!selected.length && basket.length ? ` · 篮中 ${basket.length}` : ''}
            </span>
            <button
              type="button" disabled={!selected.length}
              onClick={() => {
                const items = addReposToBasket(selected);
                toast(`已加入对比篮（${items.length}/${BASKET_LIMIT}）`);
              }}
              className="rounded-full border border-hairline px-3 py-1.5 hover:bg-secondary disabled:opacity-40"
            >
              加入对比篮
            </button>
            <button
              type="button" disabled={targets.length < 2}
              onClick={() => router.push(compareHref(targets, ideaId))}
              className="btn-obsidian rounded-full px-3 py-1.5 font-medium disabled:opacity-40"
            >
              直接深度对比 →
            </button>
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            {candidates.map((candidate, index) => (
              <CandidateCard
                key={candidate.repo.fullName}
                candidate={candidate}
                ideaId={ideaId}
                index={index}
                selectable
                example={example}
                selected={selected.includes(candidate.repo.fullName)}
                onToggleSelect={() => toggle(candidate.repo.fullName)}
              />
            ))}
          </div>
        </>
      ) : done ? (
        <p className="rounded-xl border border-dashed border-hairline-strong p-4 text-muted-foreground">
          没有找到符合条件的候选。可以放宽条件或减少排除词后重试。
        </p>
      ) : null}
    </section>
  );
}
