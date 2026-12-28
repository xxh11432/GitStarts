import Link from 'next/link';
import { ArrowLeft, ArrowRight } from 'lucide-react';

export default function Pagination({
  page,
  totalPages,
  base,
}: {
  page: number;
  totalPages: number;
  base: string;
}) {
  if (totalPages <= 1) {
    return null;
  }
  return (
    <nav
      className="flex items-center justify-between gap-3 border-t border-hairline pt-4 text-[13px]"
      aria-label="分页"
    >
      {page > 1 ? (
        <Link
          href={`${base}?page=${page - 1}`}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
        >
          <ArrowLeft className="size-3.5" aria-hidden />
          上一页
        </Link>
      ) : (
        <span className="text-[12.5px] text-ink-3">已是第一页</span>
      )}
      <span className="font-mono text-[12px] tabular-nums text-ink-3">
        第 {page} / {totalPages} 页
      </span>
      {page < totalPages ? (
        <Link
          href={`${base}?page=${page + 1}`}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground transition-colors hover:border-hairline-strong hover:bg-secondary"
        >
          下一页
          <ArrowRight className="size-3.5" aria-hidden />
        </Link>
      ) : (
        <span className="text-[12.5px] text-ink-3">已到最后一页</span>
      )}
    </nav>
  );
}
