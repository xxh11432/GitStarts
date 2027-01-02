'use client';

import dynamic from 'next/dynamic';
import { useMemo, useState } from 'react';
import { Download } from 'lucide-react';

import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { cn } from '@/lib/utils';
import { comparisonMarkdown, type CompareCell, type CompareResultView } from '@/lib/compare';

const EvidenceDrawer = dynamic(() => import('./EvidenceDrawer'), { ssr: false });

function confidenceLabel(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

function cellKey(dimensionKey: string, repoKey: string): string {
  return `${dimensionKey}::${repoKey}`;
}

export default function CompareMatrix({ result }: { result: CompareResultView }) {
  const example = result.schemaVersion === 'example';
  const [active, setActive] = useState<CompareCell | null>(null);
  const [drawerLoaded, setDrawerLoaded] = useState(false);
  const [diffOnly, setDiffOnly] = useState(false);

  const repoKeys = useMemo(
    () => result.repos.map((repo) => repo.fullName),
    [result.repos],
  );
  const recommendedSet = useMemo(
    () => new Set(result.verdict.recommended),
    [result.verdict.recommended],
  );
  const cellMap = useMemo(() => {
    const map = new Map<string, CompareCell>();
    for (const cell of result.cells) {
      map.set(cellKey(cell.dimensionKey, cell.repoKey), cell);
    }
    return map;
  }, [result.cells]);

  const dimLabelMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const dim of result.dimensions) {
      map.set(dim.key, dim.label);
    }
    return map;
  }, [result.dimensions]);

  const openDrawer = (cell: CompareCell) => {
    setDrawerLoaded(true);
    setActive(cell);
  };

  const download = () => {
    const blob = new Blob([comparisonMarkdown(result)], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `gitstars-compare-${Date.now()}.md`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-[12.5px] text-ink-3">
          {result.repos.length} 个仓库 · {result.dimensions.length} 个固定维度
          {result.cached ? ' · 命中 7 天结果缓存' : ''}
          {' · '}{example ? '点击「证据」查看示例摘要' : '点击「证据」打开右侧原文抽屉'}
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <label className="inline-flex cursor-pointer items-center gap-2 text-[13px] text-foreground">
            <input
              type="checkbox"
              checked={diffOnly}
              onChange={(event) => setDiffOnly(event.target.checked)}
              className="size-3.5 rounded accent-foreground"
            />
            仅看存在差异的维度
          </label>
          <button
            type="button"
            onClick={download}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
          >
            <Download className="size-3.5" aria-hidden />
            导出 Markdown
          </button>
        </div>
      </div>

      {result.degraded ? (
        <Alert className="rounded-xl border-hairline bg-secondary text-foreground">
          <AlertDescription className="text-[12.5px] text-muted-foreground">
            本次对比有部分仓库或维度降级为「信息不足」，建议打开原文人工确认。
          </AlertDescription>
        </Alert>
      ) : null}

      <p className="text-[12px] text-ink-3 md:hidden">横向滑动查看全部仓库 →</p>

      <div className="surface-card overflow-x-auto">
        <table className="w-full min-w-[580px] sm:min-w-[840px] border-collapse text-left">
          <caption className="sr-only">
            {result.repos.length} 个仓库在 {result.dimensions.length} 个维度上的逐格证据对比矩阵
          </caption>
          <thead>
            <tr className="border-b border-hairline-strong bg-secondary/50">
              <th
                scope="col"
                className="sticky left-0 top-0 z-30 w-[100px] bg-secondary/90 px-3 sm:w-[152px] sm:px-5 py-4 text-[12.5px] font-medium text-ink-3 backdrop-blur-sm"
              >
                评估维度
              </th>
              {result.repos.map((repo) => {
                const recommended = recommendedSet.has(repo.fullName);
                return (
                  <th
                    key={repo.fullName}
                    scope="col"
                    className="sticky top-0 z-20 min-w-[220px] px-3 sm:min-w-[235px] sm:px-5 py-4 align-top"
                  >
                    <div className="flex items-start justify-between gap-2.5">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <RepoLogo owner={repo.owner} size="sm" offline={example} />
                        <div className="min-w-0">
                          <RepoIdent fullName={repo.fullName} size="md" external={example} />
                          <div className="mt-0.5 font-mono text-[11.5px] font-normal text-ink-3">
                            {[
                              repo.language,
                              repo.license,
                              repo.stars ? `${(repo.stars / 1000).toFixed(1)}k ★` : null,
                            ]
                              .filter(Boolean)
                              .join(' · ') || '元数据待补充'}
                          </div>
                        </div>
                      </div>
                      {recommended ? (
                        <span className="inline-flex shrink-0 items-center gap-1.5 pt-0.5 text-[11.5px] font-medium text-success whitespace-nowrap">
                          <span className="size-1.5 rounded-full bg-success" aria-hidden />
                          推荐
                        </span>
                      ) : null}
                    </div>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {result.dimensions.map((dimension) => {
              const rowCells = repoKeys.map((repoKey) =>
                cellMap.get(cellKey(dimension.key, repoKey)),
              );
              const values = new Set(
                rowCells
                  .map((cell) => cell?.value?.trim())
                  .filter((value): value is string => Boolean(value) && value !== '信息不足'),
              );
              const hasDiff = values.size > 1;
              if (diffOnly && !hasDiff) {
                return null;
              }
              return (
                <tr
                  key={dimension.key}
                  className={cn(
                    'border-b border-hairline last:border-b-0',
                    hasDiff && 'compare-row-diff',
                  )}
                >
                  <th
                    scope="row"
                    className="sticky left-0 z-10 w-[100px] bg-card px-3 sm:w-[152px] sm:px-5 py-[18px] align-top"
                  >
                    <div className="text-[13px] font-semibold text-foreground">{dimension.label}</div>
                    <span
                      className={cn(
                        'mt-1 inline-block text-[11.5px] font-medium',
                        hasDiff ? 'text-gold' : 'text-ink-4',
                      )}
                    >
                      {hasDiff ? '存在差异' : '基本一致'}
                    </span>
                  </th>
                  {rowCells.map((cell, index) => {
                    const repoKey = repoKeys[index];
                    if (!cell) {
                      return (
                        <td
                          key={repoKey}
                          className="px-5 py-[18px] align-top text-[13px] italic text-ink-3"
                        >
                          信息不足
                        </td>
                      );
                    }
                    const insufficient = cell.value === '信息不足';
                    return (
                      <td key={repoKey} className="px-3 py-[18px] align-top [overflow-wrap:anywhere] sm:px-5">
                        <p
                          className={cn(
                            'whitespace-pre-wrap text-[13.5px] leading-[1.7]',
                            insufficient ? 'italic text-ink-3' : 'text-foreground',
                          )}
                        >
                          {cell.value}
                        </p>
                        <div className="mt-3 flex items-center justify-between gap-2 text-[11.5px] text-ink-3">
                          <span className="font-mono tabular-nums">
                            {example ? '离线示例' : `置信度 ${confidenceLabel(cell.confidence)}`}
                          </span>
                          {cell.evidence.length > 0 ? (
                            <button
                              type="button"
                              onClick={() => openDrawer(cell)}
                              className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-[11.5px] font-medium text-muted-foreground transition-colors hover:bg-foreground hover:text-background"
                            >
                              证据 ({cell.evidence.length}) ↗
                            </button>
                          ) : (
                            <span>无引用片段</span>
                          )}
                        </div>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* 高对比深曜石选型建议卡 */}
      <section aria-label="选型结论建议" className="verdict-surface p-6 sm:px-7 sm:py-[26px]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="font-serif text-[21px] font-semibold">选型建议</h2>
            {result.verdict.recommended.length > 0 ? (
              result.verdict.recommended.map((repoKey, i) => (
                <span
                  key={repoKey}
                  className={
                    i === 0
                      ? 'inline-flex items-center rounded-full border border-[#e5b55c]/35 bg-[#e5b55c]/15 px-3 py-1 font-mono text-[12px] text-[#f2c977]'
                      : 'inline-flex items-center rounded-full bg-white/[0.08] px-3 py-1 font-mono text-[12px] text-[#d4d4dc]'
                  }
                >
                  {i === 0 ? `优先 ${repoKey}` : `备选 ${repoKey}`}
                </span>
              ))
            ) : (
              <span className="inline-flex items-center rounded-full bg-white/[0.08] px-3 py-1 text-[12.5px] text-[#d4d4dc]">
                证据不足，暂不推荐
              </span>
            )}
          </div>
          <span className="text-[12px] text-[var(--verdict-ink-2)]">
            {example ? '示例对比 · 未核验仓库原文' : '仅基于已采集 README 与 Manifest 证据'}
          </span>
        </div>

        <div className="mt-[18px] grid gap-7 border-t border-[var(--verdict-border)] pt-[18px] md:grid-cols-2">
          <div>
            <h3 className="mb-2.5 text-[13px] font-medium text-[var(--verdict-ink)]">{example ? '示例场景' : '推荐依据'}</h3>
            {result.verdict.reasons.length > 0 ? (
              <ul className="flex flex-col gap-2 text-[13.5px] leading-[1.7] text-[var(--verdict-ink-2)]">
                {result.verdict.reasons.map((reason) => (
                  <li key={reason}>· {reason}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-[var(--verdict-ink-2)]">当前证据不足以形成明确推荐理由。</p>
            )}
          </div>

          <div>
            <h3 className="mb-2.5 text-[13px] font-medium text-[var(--verdict-ink)]">
              上线前仍需人工核实
            </h3>
            {result.verdict.caveats.length > 0 ? (
              <ul className="flex flex-col gap-2 text-[13.5px] leading-[1.7] text-[var(--verdict-ink-2)]">
                {result.verdict.caveats.map((caveat) => (
                  <li key={caveat}>· {caveat}</li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-[var(--verdict-ink-2)]">
                请结合仓库根目录 LICENSE 与实际部署环境进行最终复核。
              </p>
            )}
          </div>
        </div>
      </section>

      {drawerLoaded ? (
        <EvidenceDrawer
          example={example}
          cell={active}
          dimensionLabel={active ? dimLabelMap.get(active.dimensionKey) ?? active.dimensionKey : ''}
          onClose={() => setActive(null)}
        />
      ) : null}
    </section>
  );
}
