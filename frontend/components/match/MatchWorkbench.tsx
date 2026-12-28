'use client';

import {
  startTransition,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from 'react';
import { useRouter } from 'next/navigation';
import { RotateCcw, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';

import CandidateCard from './CandidateCard';
import ConditionEditor from './ConditionEditor';
import { Alert, AlertDescription } from '@/components/ui/alert';
import {
  BASKET_CHANGE_EVENT,
  BASKET_LIMIT,
  addReposToBasket,
  compareHref,
  readBasket,
} from '@/lib/compare-basket';
import { MATCH_STATE_KEY, clearState, readState, writeState } from '@/lib/workbench-storage';
import { cn } from '@/lib/utils';
import {
  MatchError,
  saveIdeaConditions,
  streamMatch,
  type MatchCandidate,
  type MatchCondition,
  type MatchStage,
  type Requirement,
} from '@/lib/match';

interface MatchCache {
  rawText: string;
  requirement: Requirement | null;
  candidates: MatchCandidate[];
  ideaId: number | null;
  meta: { total: number; tookMs: number; cached: boolean } | null;
}

const STAGES: { key: MatchStage; label: string; detail: string }[] = [
  { key: 'filtering', label: '抽取条件', detail: '只取明确说过的硬条件' },
  { key: 'retrieving', label: '召回候选', detail: 'README 片段与关键词补充' },
  { key: 'reranking', label: '精排打分', detail: '多子问题语义与条件分解' },
];

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

function formatCondValue(value: MatchCondition['value']): string {
  return Array.isArray(value) ? value.join('/') : String(value);
}

export default function MatchWorkbench({ initialQuery = '' }: { initialQuery?: string }) {
  const [rawText, setRawText] = useState(initialQuery);
  const [requirement, setRequirement] = useState<Requirement | null>(null);
  const [candidates, setCandidates] = useState<MatchCandidate[]>([]);
  const [ideaId, setIdeaId] = useState<number | null>(null);
  const [phase, setPhase] = useState<'idle' | 'streaming' | 'saving'>('idle');
  const [stage, setStage] = useState<MatchStage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [meta, setMeta] = useState<{ total: number; tookMs: number; cached: boolean } | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [basket, setBasket] = useState<string[]>([]);
  const [editorOpen, setEditorOpen] = useState(false);
  const [hydrated, setHydrated] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const dirtyRef = useRef(false);
  const bootedQueryRef = useRef(false);
  const router = useRouter();
  const busy = phase !== 'idle';

  const selectedSet = useMemo(() => new Set(selected), [selected]);

  // 恢复上次匹配结果；如果从首页带了 ?q=...，优先触发新查询并清理 URL 参数
  useEffect(() => {
    const trimmedInitial = initialQuery.trim();
    if (trimmedInitial) {
      setRawText(trimmedInitial);
      setHydrated(true);
      if (!bootedQueryRef.current) {
        bootedQueryRef.current = true;
        window.history.replaceState(null, '', '/match');
        void run({ rawText: trimmedInitial }, true);
      }
      return;
    }

    const cached = readState<MatchCache>(MATCH_STATE_KEY);
    if (cached) {
      setRawText(cached.rawText ?? '');
      setRequirement(cached.requirement ?? null);
      setCandidates(Array.isArray(cached.candidates) ? cached.candidates : []);
      setIdeaId(typeof cached.ideaId === 'number' ? cached.ideaId : null);
      setMeta(cached.meta ?? null);
    }
    setHydrated(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!hydrated || !dirtyRef.current) {
      return;
    }
    const timer = setTimeout(() => {
      writeState(MATCH_STATE_KEY, { rawText, requirement, candidates, ideaId, meta });
    }, 200);
    return () => clearTimeout(timer);
  }, [hydrated, rawText, requirement, candidates, ideaId, meta]);

  useEffect(() => {
    const sync = () => setBasket(readBasket());
    sync();
    window.addEventListener(BASKET_CHANGE_EVENT, sync);
    return () => window.removeEventListener(BASKET_CHANGE_EVENT, sync);
  }, []);

  const markDirty = () => {
    dirtyRef.current = true;
  };

  const clearResults = () => {
    markDirty();
    setRawText('');
    setRequirement(null);
    setCandidates([]);
    setIdeaId(null);
    setMeta(null);
    setSelected([]);
    setError(null);
    setEditorOpen(false);
    clearState(MATCH_STATE_KEY);
  };

  const toggleSelected = (fullName: string) => {
    setSelected((current) => {
      if (current.includes(fullName)) {
        return current.filter((item) => item !== fullName);
      }
      if (current.length >= BASKET_LIMIT) {
        toast('一次最多勾选 4 个候选');
        return current;
      }
      return [...current, fullName];
    });
  };

  const addSelectedToBasket = () => {
    if (selected.length === 0) return;
    const merged = addReposToBasket(selected);
    setBasket(merged);
    toast(`已加入对比篮（当前 ${merged.length}/${BASKET_LIMIT}）`);
    setSelected([]);
  };

  const goDirectCompare = () => {
    const targets = selected.length >= 2 ? selected : basket;
    if (targets.length < 2) {
      toast('至少选择 2 个仓库才能开始对比');
      return;
    }
    const merged = selected.length >= 2 ? addReposToBasket(selected) : basket;
    router.push(compareHref(merged, ideaId));
  };

  const run = async (
    payload: { rawText?: string; ideaId?: number | null; structured?: Requirement },
    resetConditions: boolean,
  ) => {
    markDirty();
    setError(null);
    setMeta(null);
    setCandidates([]);
    setSelected([]);
    if (resetConditions) {
      setRequirement(null);
      setIdeaId(null);
      setEditorOpen(false);
    }
    setPhase('streaming');
    setStage('filtering');

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamMatch(
        payload,
        {
          onParsed: (parsed, parsedIdeaId) => {
            setRequirement(parsed);
            if (typeof parsedIdeaId === 'number') {
              setIdeaId(parsedIdeaId);
            }
          },
          onStatus: (next) => setStage(next),
          onCandidate: (candidate) => {
            startTransition(() => {
              setCandidates((current) => [...current, candidate]);
            });
          },
          onDone: (done) => {
            setMeta({ total: done.total, tookMs: done.tookMs, cached: done.cached });
            if (typeof done.ideaId === 'number') {
              setIdeaId(done.ideaId);
            }
          },
          onError: (event) => setError(event.message),
        },
        controller.signal,
      );
    } catch (err) {
      if (isAbortError(err)) {
        return;
      }
      setError(err instanceof MatchError ? err.message : '网络异常，请检查连接后重试');
    } finally {
      abortRef.current = null;
      setPhase('idle');
      setStage(null);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = rawText.trim();
    if (!text || busy) return;
    void run({ rawText: text }, true);
  };

  const applyConditions = async () => {
    if (!requirement || !ideaId || busy) return;
    setError(null);
    setCandidates([]);
    setMeta(null);
    setPhase('saving');
    try {
      await saveIdeaConditions(ideaId, requirement);
      await run({ ideaId, structured: requirement }, false);
    } catch (err) {
      setError(err instanceof MatchError ? err.message : '保存条件失败，请稍后重试');
      setPhase('idle');
    }
  };

  const removeChip = (group: 'must' | 'should' | 'exclude', index: number) => {
    if (!requirement) return;
    markDirty();
    if (group === 'exclude') {
      setRequirement({
        ...requirement,
        exclude: requirement.exclude.filter((_, i) => i !== index),
      });
    } else {
      setRequirement({
        ...requirement,
        [group]: requirement[group].filter((_, i) => i !== index),
      });
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setPhase('idle');
    setStage(null);
  };

  const activeStage = stage ? STAGES.findIndex((item) => item.key === stage) : -1;
  const canRetry = !busy && error !== null && rawText.trim().length > 0;
  const canCompare = selected.length >= 2 || basket.length >= 2;

  return (
    <div className="flex flex-col gap-5">
      <form onSubmit={submit} className="composer-box">
        <label htmlFor="match-input" className="sr-only">
          描述选型需求
        </label>
        <textarea
          id="match-input"
          value={rawText}
          onChange={(event) => setRawText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          rows={3}
          maxLength={4000}
          disabled={busy}
          placeholder="例如：团队需要私有部署中文知识库，必须支持 Docker Compose 与 MIT 许可，近期持续维护…"
          className="min-h-[96px] w-full resize-none border-0 bg-transparent px-5 pb-2.5 pt-[18px] text-[14.5px] leading-[1.65] text-foreground outline-none placeholder:text-ink-3 disabled:opacity-70"
        />
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline px-4 pb-3 pt-2.5">
          <span className="text-[12.5px] text-ink-3">
            排序依据多子问题语义精排得分，许可证与活跃度作为透明风险提示。
          </span>
          {phase === 'streaming' ? (
            <button
              type="button"
              onClick={stop}
              className="inline-flex h-[34px] items-center rounded-full border border-hairline bg-card px-4 text-[13px] font-medium text-foreground hover:bg-secondary"
            >
              停止
            </button>
          ) : (
            <button
              type="submit"
              disabled={!rawText.trim() || busy}
              className="btn-obsidian inline-flex h-[34px] items-center rounded-full px-4 text-[13px] font-medium disabled:opacity-45"
            >
              {candidates.length > 0 ? '重新匹配' : '开始匹配 →'}
            </button>
          )}
        </div>
      </form>

      {error ? (
        <Alert
          variant="destructive"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border-destructive/30 bg-destructive/5 px-4 py-3"
        >
          <AlertDescription className="text-[13px]">{error}</AlertDescription>
          {canRetry ? (
            <button
              type="button"
              onClick={() => void run({ rawText: rawText.trim() }, true)}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground hover:bg-secondary"
            >
              <RotateCcw className="size-3.5" aria-hidden />
              重试
            </button>
          ) : null}
        </Alert>
      ) : null}

      {phase === 'streaming' || phase === 'saving' ? (
        <div className="surface-card overflow-hidden">
          <div className="grid divide-y divide-border sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            {STAGES.map((item, index) => {
              const isActive = phase === 'saving' ? false : index === activeStage;
              const isDone = phase === 'saving' ? index <= 2 : index < activeStage;
              return (
                <div key={item.key} className={cn('px-4 py-3', isActive && 'bg-secondary/60')}>
                  <div className="flex items-center gap-2 text-[13px] font-medium">
                    <span
                      aria-hidden
                      className={cn(
                        'size-1.5 rounded-full',
                        isDone
                          ? 'bg-success'
                          : isActive
                            ? 'animate-pulse bg-gold-bright'
                            : 'bg-ink-4',
                      )}
                    />
                    <span className={isActive ? 'text-foreground' : 'text-muted-foreground'}>
                      {item.label}
                    </span>
                  </div>
                  <p className="mt-0.5 pl-3.5 text-[12px] text-ink-3">{item.detail}</p>
                </div>
              );
            })}
          </div>
          {phase === 'saving' ? (
            <p className="border-t border-hairline px-4 py-2 text-[12px] text-gold">
              正在保存修改后的条件…
            </p>
          ) : null}
        </div>
      ) : null}

      {/* 精简条件条 */}
      {requirement ? (
        <section aria-label="已抽取的结构化条件" className="surface-card flex flex-wrap items-center gap-x-4 gap-y-2.5 px-4 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 text-[12px] font-medium text-ink-3">硬条件</span>
            {requirement.must.length > 0 ? (
              requirement.must.map((c, i) => (
                <span
                  key={`m-${i}`}
                  className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-[12px] text-foreground"
                >
                  {c.key}：{formatCondValue(c.value)}
                  <button
                    type="button"
                    onClick={() => removeChip('must', i)}
                    aria-label={`移除 ${c.key}`}
                    className="text-ink-3 hover:text-destructive"
                  >
                    <X className="size-3" aria-hidden />
                  </button>
                </span>
              ))
            ) : (
              <span className="text-[12px] text-ink-3">无</span>
            )}
          </div>

          {requirement.should.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[12px] font-medium text-ink-3">软偏好</span>
              {requirement.should.map((c, i) => (
                <span
                  key={`s-${i}`}
                  className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-[12px] text-foreground"
                >
                  {c.key}：{formatCondValue(c.value)}
                  <button
                    type="button"
                    onClick={() => removeChip('should', i)}
                    aria-label={`移除 ${c.key}`}
                    className="text-ink-3 hover:text-destructive"
                  >
                    <X className="size-3" aria-hidden />
                  </button>
                </span>
              ))}
            </div>
          ) : null}

          {requirement.exclude.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[12px] font-medium text-ink-3">排除</span>
              {requirement.exclude.map((item, i) => (
                <span
                  key={`e-${i}`}
                  className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-[12px] text-foreground"
                >
                  {item}
                  <button
                    type="button"
                    onClick={() => removeChip('exclude', i)}
                    aria-label={`移除排除词 ${item}`}
                    className="text-ink-3 hover:text-destructive"
                  >
                    <X className="size-3" aria-hidden />
                  </button>
                </span>
              ))}
            </div>
          ) : null}

          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              onClick={() => setEditorOpen((v) => !v)}
              className="text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              {editorOpen ? '收起编辑器' : '编辑条件'}
            </button>
            <button
              type="button"
              onClick={() => void applyConditions()}
              disabled={busy || !ideaId}
              className="inline-flex h-[30px] items-center rounded-full border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary disabled:opacity-45"
            >
              应用条件重排
            </button>
          </div>
        </section>
      ) : null}

      {requirement && editorOpen ? (
        <ConditionEditor
          requirement={requirement}
          onChange={(next) => {
            markDirty();
            setRequirement(next);
          }}
          onApply={() => void applyConditions()}
          disabled={busy}
        />
      ) : null}

      {/* 结果摘要与批量对比操作条 */}
      {meta || candidates.length > 0 ? (
        <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
          <div className="text-[13px] text-muted-foreground">
            {meta ? (
              <>
                找到{' '}
                <strong className="font-mono font-medium tabular-nums text-foreground">
                  {meta.total}
                </strong>{' '}
                个高相关候选 · 耗时 <span className="font-mono tabular-nums">{meta.tookMs} ms</span>
                {meta.cached ? ' · 命中 10 分钟缓存' : ''}
              </>
            ) : (
              <span>已召回 {candidates.length} 个候选，仍在流式返回…</span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[12.5px] text-ink-3">
              已勾选{' '}
              <strong className="font-mono font-medium tabular-nums text-foreground">
                {selected.length}/{BASKET_LIMIT}
              </strong>
            </span>
            <button
              type="button"
              onClick={addSelectedToBasket}
              disabled={selected.length === 0}
              className="inline-flex h-[30px] items-center rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary disabled:opacity-40"
            >
              加入对比篮
            </button>
            <button
              type="button"
              onClick={goDirectCompare}
              disabled={!canCompare}
              className="btn-obsidian inline-flex h-[30px] items-center rounded-full px-3.5 text-[12.5px] font-medium disabled:opacity-40"
            >
              直接对比 →
            </button>
            {requirement || candidates.length > 0 ? (
              <button
                type="button"
                onClick={clearResults}
                aria-label="清空结果"
                className="inline-flex h-[30px] items-center gap-1 rounded-lg px-2 text-[12.5px] text-ink-3 transition-colors hover:bg-secondary hover:text-foreground"
              >
                <Trash2 className="size-3.5" aria-hidden />
                清空
              </button>
            ) : null}
          </div>
        </div>
      ) : null}

      {candidates.length > 0 ? (
        <section aria-live="polite" className="stagger flex flex-col gap-4">
          {candidates.map((candidate, index) => (
            <CandidateCard
              key={candidate.repo.fullName}
              candidate={candidate}
              ideaId={ideaId}
              index={index}
              selectable
              selected={selectedSet.has(candidate.repo.fullName)}
              onToggleSelect={() => toggleSelected(candidate.repo.fullName)}
            />
          ))}
        </section>
      ) : null}

      {!busy && requirement && candidates.length === 0 && !error ? (
        <div className="rounded-xl border border-dashed border-hairline-strong bg-card px-6 py-12 text-center">
          <h2 className="text-[15px] font-medium text-foreground">没有找到符合条件的候选</h2>
          <p className="mx-auto mt-1.5 max-w-md text-[13px] text-muted-foreground">
            可以放宽硬条件、减少排除词，或换一种更直接的功能描述再试。
          </p>
        </div>
      ) : null}
    </div>
  );
}
