'use client';

import { startTransition, useEffect, useRef, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import { toast } from 'sonner';

import CompareMatrix from './CompareMatrix';
import RepoLogo from '@/components/repo-logo';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Progress } from '@/components/ui/progress';
import { readBasket } from '@/lib/compare-basket';
import { COMPARE_STATE_KEY, readState, writeState } from '@/lib/workbench-storage';
import {
  CompareRequestError,
  shareComparison,
  streamCompare,
  type CompareCell,
  type CompareDone,
  type ComparePlan,
  type CompareResultView,
  type CompareVerdict,
  type ComparisonDetail,
} from '@/lib/compare';

const REPO_PATTERN = /^[\w.-]+\/[\w.-]+$/;

interface CompareCache {
  repos: string[];
  rawText: string;
  ideaId: number | null;
  plan: ComparePlan | null;
  cells: Record<string, CompareCell>;
  verdict: CompareVerdict | null;
  done: CompareDone | null;
  shareUrl: string | null;
}

function normalizeRepoKey(value: string): string | null {
  const key = value.trim().replace(/^https?:\/\/github\.com\//i, '').replace(/\/+$/, '');
  return REPO_PATTERN.test(key) ? key : null;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export default function CompareWorkbench({
  initialRepos,
  initialIdeaId,
  initialRawText = '',
  initialComparison = null,
}: {
  initialRepos: string[];
  initialIdeaId: number | null;
  initialRawText?: string;
  initialComparison?: ComparisonDetail | null;
}) {
  const [repos, setRepos] = useState<string[]>(initialRepos);
  const [repoInput, setRepoInput] = useState('');
  const [rawText, setRawText] = useState(initialRawText);
  const [ideaId, setIdeaId] = useState<number | null>(initialIdeaId);
  const [force, setForce] = useState(false);
  const [plan, setPlan] = useState<ComparePlan | null>(null);
  const [cells, setCells] = useState<Record<string, CompareCell>>({});
  const [verdict, setVerdict] = useState<CompareVerdict | null>(null);
  const [done, setDone] = useState<CompareDone | null>(null);
  const [phase, setPhase] = useState<'idle' | 'streaming' | 'sharing'>('idle');
  const [error, setError] = useState<string | null>(null);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [hydrated, setHydrated] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const dirtyRef = useRef(false);
  const busy = phase !== 'idle';
  const hasUrlSeed =
    initialRepos.length > 0 || initialIdeaId != null || initialRawText.trim().length > 0;

  useEffect(() => {
    if (!hasUrlSeed) {
      const cached = readState<CompareCache>(COMPARE_STATE_KEY);
      if (cached) {
        setRepos(Array.isArray(cached.repos) ? cached.repos : []);
        setRawText(cached.rawText ?? '');
        setIdeaId(typeof cached.ideaId === 'number' ? cached.ideaId : null);
        setPlan(cached.plan ?? null);
        setCells(cached.cells ?? {});
        setVerdict(cached.verdict ?? null);
        setDone(cached.done ?? null);
        setShareUrl(cached.shareUrl ?? null);
      } else {
        const basket = readBasket();
        if (basket.length > 0) {
          setRepos(basket);
        }
      }
    } else if (initialRepos.length === 0 && !initialComparison) {
      const basket = readBasket();
      if (basket.length > 0) {
        setRepos(basket);
      }
    }
    setHydrated(true);
  }, [hasUrlSeed, initialRepos.length, initialComparison]);

  useEffect(() => {
    if (!hydrated || !dirtyRef.current) {
      return;
    }
    const timer = setTimeout(() => {
      writeState(COMPARE_STATE_KEY, {
        repos,
        rawText,
        ideaId,
        plan,
        cells,
        verdict,
        done,
        shareUrl,
      });
    }, 300);
    return () => clearTimeout(timer);
  }, [hydrated, repos, rawText, ideaId, plan, cells, verdict, done, shareUrl]);

  const markDirty = () => {
    dirtyRef.current = true;
  };

  const addRepo = (raw: string) => {
    const key = normalizeRepoKey(raw);
    if (!key) {
      setError('仓库格式应为 owner/name');
      return;
    }
    if (repos.some((item) => item.toLowerCase() === key.toLowerCase())) {
      setError('这个仓库已经在对比列表里');
      return;
    }
    if (repos.length >= 4) {
      setError('一次最多对比 4 个仓库');
      return;
    }
    setError(null);
    markDirty();
    setRepos([...repos, key]);
    setRepoInput('');
  };

  const removeRepo = (key: string) => {
    markDirty();
    setRepos(repos.filter((item) => item !== key));
  };

  const reset = () => {
    setPlan(null);
    setCells({});
    setVerdict(null);
    setDone(null);
    setError(null);
    setShareUrl(null);
    setCopied(false);
  };

  const run = async () => {
    if (repos.length < 2 || repos.length > 4) {
      setError('请选择 2–4 个仓库');
      return;
    }
    if (!ideaId && !rawText.trim()) {
      setError('请先填写选型场景，或从匹配结果进入');
      return;
    }
    markDirty();
    reset();
    setPhase('streaming');

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamCompare(
        {
          ideaId: ideaId ?? undefined,
          rawText: ideaId ? undefined : rawText.trim(),
          repoKeys: repos,
          force,
        },
        {
          onPlan: (next) => setPlan(next),
          onCell: (cell) => {
            startTransition(() => {
              setCells((current) => ({
                ...current,
                [`${cell.dimensionKey}::${cell.repoKey}`]: cell,
              }));
            });
          },
          onVerdict: (next) => setVerdict(next),
          onDone: (next) => setDone(next),
          onError: (event) => setError(event.message),
        },
        controller.signal,
      );
    } catch (err) {
      if (isAbortError(err)) {
        return;
      }
      setError(err instanceof CompareRequestError ? err.message : '网络异常，请稍后重试');
    } finally {
      abortRef.current = null;
      setPhase('idle');
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!busy) {
      void run();
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setPhase('idle');
  };

  const share = async () => {
    if (!done?.comparisonId || busy) return;
    setPhase('sharing');
    setError(null);
    try {
      const token = await shareComparison(done.comparisonId);
      const url = `${window.location.origin}/compare/s/${token}`;
      markDirty();
      setShareUrl(url);
      try {
        await navigator.clipboard.writeText(url);
        setCopied(true);
        toast('已复制只读分享链接（不含账号与需求原文）');
      } catch {
        setCopied(false);
        toast('已生成只读分享链接');
      }
    } catch (err) {
      setError(err instanceof CompareRequestError ? err.message : '分享失败，请稍后重试');
    } finally {
      setPhase('idle');
    }
  };

  const result: CompareResultView | null =
    plan && verdict
      ? {
          schemaVersion: plan.schemaVersion,
          dimensions: plan.dimensions,
          repos: plan.repos,
          cells: Object.values(cells),
          verdict,
          generatedAt: done?.generatedAt ?? new Date().toISOString(),
          comparisonId: done?.comparisonId ?? null,
          cached: done?.cached ?? plan.cached,
        }
      : null;

  const expected = plan ? plan.dimensions.length * plan.repos.length : 0;
  const ready = Object.keys(cells).length;

  return (
    <div className="flex flex-col gap-6">
      <section className="surface-card flex flex-col gap-3.5 px-5 py-[18px]">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 text-[12.5px] font-medium text-ink-3">
            对比对象（{repos.length}/4）
          </span>
          {repos.map((repo) => (
            <span
              key={repo}
              className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-2.5 py-1 font-mono text-[12px] text-foreground"
            >
              <RepoLogo owner={repo} size="xs" />
              <span translate="no">{repo}</span>
              <button
                type="button"
                onClick={() => removeRepo(repo)}
                disabled={busy}
                aria-label={`移除 ${repo}`}
                className="text-ink-3 transition-colors hover:text-destructive disabled:opacity-50"
              >
                <X className="size-3" aria-hidden />
              </button>
            </span>
          ))}
          {repos.length < 4 ? (
            <div className="inline-flex items-center gap-1.5">
              <input
                value={repoInput}
                onChange={(event) => setRepoInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    addRepo(repoInput);
                  }
                }}
                disabled={busy}
                placeholder="+ 输入 owner/name 或粘贴 GitHub 链接…"
                aria-label="添加对比仓库"
                className="h-[30px] w-[230px] rounded-full border border-hairline bg-background px-3 font-mono text-[12px] text-foreground outline-none placeholder:font-sans placeholder:text-ink-3 focus:border-foreground"
              />
              {repoInput.trim() ? (
                <button
                  type="button"
                  onClick={() => addRepo(repoInput)}
                  disabled={busy}
                  className="inline-flex h-[30px] items-center rounded-full border border-hairline bg-card px-3 text-[12px] font-medium text-foreground hover:bg-secondary"
                >
                  添加
                </button>
              ) : null}
            </div>
          ) : null}
        </div>

        <form onSubmit={submit} className="flex flex-col gap-3 border-t border-hairline pt-3.5">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start">
            <label htmlFor="compare-requirement" className="shrink-0 pt-2 text-[13px] font-medium text-foreground">
              选型场景：
            </label>
            <textarea
              id="compare-requirement"
              value={rawText}
              onChange={(event) => {
                markDirty();
                setRawText(event.target.value);
                if (event.target.value.trim()) {
                  setIdeaId(null);
                }
              }}
              rows={2}
              maxLength={4000}
              disabled={busy}
              placeholder={
                ideaId
                  ? `已关联匹配记录 #${ideaId}（留空直接使用该记录需求）`
                  : '例如：团队需要私有部署中文知识库，必须支持 Docker Compose 与 MIT 许可'
              }
              className="field-sizing-content min-h-[42px] flex-1 resize-none rounded-lg border border-hairline bg-background px-3 py-2 text-[13.5px] leading-relaxed text-foreground outline-none placeholder:text-ink-3 focus:border-foreground"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex cursor-pointer items-center gap-2 text-[12.5px] text-muted-foreground">
              <input
                type="checkbox"
                checked={force}
                onChange={(event) => setForce(event.target.checked)}
                disabled={busy}
                className="size-3.5 rounded accent-foreground"
              />
              忽略 7 天结果缓存，重新生成
            </label>

            <div className="flex items-center gap-2">
              {done?.comparisonId ? (
                <button
                  type="button"
                  onClick={() => void share()}
                  disabled={busy}
                  className="inline-flex h-[32px] items-center rounded-full border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary disabled:opacity-45"
                >
                  {phase === 'sharing' ? '生成中…' : copied ? '已复制分享链接' : '复制只读分享链接'}
                </button>
              ) : null}
              {shareUrl ? (
                <a
                  href={shareUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-[12.5px] font-medium text-gold hover:underline"
                >
                  打开分享 ↗
                </a>
              ) : null}
              {phase === 'streaming' ? (
                <button
                  type="button"
                  onClick={stop}
                  className="inline-flex h-[32px] items-center rounded-full border border-hairline bg-card px-4 text-[12.5px] font-medium text-foreground hover:bg-secondary"
                >
                  停止
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={busy || repos.length < 2 || (!ideaId && !rawText.trim())}
                  className="btn-obsidian inline-flex h-[32px] items-center rounded-full px-4 text-[13px] font-medium disabled:opacity-45"
                >
                  开始对比 →
                </button>
              )}
            </div>
          </div>
        </form>
      </section>

      {error ? (
        <Alert variant="destructive" className="rounded-xl border-destructive/30 bg-destructive/5 px-4 py-3">
          <AlertDescription className="text-[13px]">{error}</AlertDescription>
        </Alert>
      ) : null}

      {phase === 'streaming' ? (
        <div className="surface-card px-5 py-3.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-[12.5px]">
            <span className="font-medium text-foreground">
              {plan ? '正在逐格生成证据对比…' : '正在准备对比维度与索引证据…'}
            </span>
            <span className="font-mono tabular-nums text-ink-3">
              {plan ? `${ready} / ${expected} 格` : '—'}
            </span>
          </div>
          <Progress
            value={expected > 0 ? Math.round((ready / expected) * 100) : 0}
            className="mt-2 h-1.5 rounded-full bg-secondary [&>div]:bg-gold-bright"
          />
        </div>
      ) : null}

      {initialComparison && !plan && phase === 'idle' ? (
        <section className="flex flex-col gap-3">
          <p className="text-[12.5px] text-ink-3">
            以下为该想法最近一次生成的对比结果（#{initialComparison.id}）；调整仓库或需求后点击「开始对比」会生成新结果。
          </p>
          <CompareMatrix result={initialComparison.result} />
        </section>
      ) : null}

      {result ? <CompareMatrix result={result} /> : null}

      {done ? (
        <div className="text-[12.5px] text-ink-3">
          生成耗时 <span className="font-mono tabular-nums">{done.tookMs} ms</span>
          {done.cached ? ' · 命中缓存（本次不扣额度）' : ''}
        </div>
      ) : null}
    </div>
  );
}
