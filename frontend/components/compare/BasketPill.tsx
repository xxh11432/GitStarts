'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { BASKET_CHANGE_EVENT, compareHref, readBasket } from '@/lib/compare-basket';
import { cn } from '@/lib/utils';

export default function BasketPill() {
  const [repos, setRepos] = useState<string[]>([]);

  useEffect(() => {
    const sync = () => setRepos(readBasket());
    sync();
    window.addEventListener(BASKET_CHANGE_EVENT, sync);
    return () => window.removeEventListener(BASKET_CHANGE_EVENT, sync);
  }, []);

  const count = repos.length;
  const href = count > 0 ? compareHref(repos) : '/compare';

  return (
    <Link
      href={href}
      aria-label={`打开对比篮，当前已选 ${count} 个仓库`}
      className={cn(
        'hidden h-8 items-center gap-1.5 rounded-full border px-2.5 pl-3 text-[12.5px] font-medium transition-colors sm:inline-flex',
        count > 0
          ? 'btn-active-gold'
          : 'border-hairline bg-card text-muted-foreground hover:border-hairline-strong hover:text-foreground',
      )}
    >
      <span className="whitespace-nowrap">对比篮</span>
      <span
        className={cn(
          'inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1.5 font-mono text-[11px] font-medium tabular-nums',
          count > 0
            ? 'bg-gold text-white dark:text-[#0B0C0E]'
            : 'bg-secondary text-muted-foreground',
        )}
      >
        {count}
      </span>
    </Link>
  );
}
