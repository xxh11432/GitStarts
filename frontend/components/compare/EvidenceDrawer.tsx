'use client';

import RepoLogo from '@/components/repo-logo';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import type { CompareCell } from '@/lib/compare';

function confidenceLabel(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

export default function EvidenceDrawer({
  example = false,
  cell,
  dimensionLabel,
  onClose,
}: {
  example?: boolean;
  cell: CompareCell | null;
  dimensionLabel: string;
  onClose: () => void;
}) {
  return (
    <Sheet open={Boolean(cell)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent
        side="right"
        className="w-full overflow-y-auto [overflow-wrap:anywhere] border-l border-hairline bg-card sm:max-w-[480px]"
      >
        {cell ? (
          <>
            <SheetHeader className="border-b border-hairline pb-4 text-left">
              <p className="text-[12px] text-ink-3">对比维度 · {dimensionLabel}</p>
              <SheetTitle className="mt-1 flex items-center gap-2.5 break-all font-mono text-[15px] font-medium">
                <RepoLogo owner={cell.repoKey} size="sm" offline={example} />
                <span>{cell.repoKey}</span>
              </SheetTitle>
              <SheetDescription className="text-[12px] text-ink-3">
                {example ? '离线示例数据 · 非实时 README 引用' : `置信度 ${confidenceLabel(cell.confidence)} · ${cell.evidence.length} 条引用片段`}
              </SheetDescription>
            </SheetHeader>

            <div className="mt-5 flex flex-col gap-3.5">
              <div className="rounded-lg bg-secondary px-4 py-3 text-[13.5px] leading-relaxed text-foreground">
                <div className="mb-1 text-[12px] text-ink-3">
                  {example ? '示例结论' : `单元格结论 · 置信度 ${confidenceLabel(cell.confidence)}`}
                </div>
                <p className="whitespace-pre-wrap">{cell.value}</p>
              </div>

              {cell.evidence.map((item, index) => (
                <article
                  key={`${item.section}-${index}`}
                  className="rounded-xl border border-hairline bg-background p-4"
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="font-mono text-[11.5px] text-ink-3">
                      证据 {index + 1} · § {item.section}
                    </span>
                    <span className="chip-matte font-mono text-[11px]">
                      {example ? '演示' : item.chunkType === 'manifest' ? 'manifest' : 'README'}
                    </span>
                  </div>
                  <p className="whitespace-pre-wrap text-[13px] leading-[1.7] text-muted-foreground">
                    {item.snippet}
                  </p>
                  {item.sourceUrl ? (
                    <a
                      href={item.sourceUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-2.5 inline-flex items-center text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
                    >
                      在 GitHub 查看原文 ↗
                    </a>
                  ) : null}
                </article>
              ))}

              {cell.evidence.length === 0 ? (
                <p className="text-[13px] text-ink-3">
                  该维度没有找到可引用的 README / manifest 片段，结论已标注为「信息不足」。
                </p>
              ) : null}
            </div>
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
