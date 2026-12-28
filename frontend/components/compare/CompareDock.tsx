'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { toast } from 'sonner';

import RepoLogo from '@/components/repo-logo';
import {
  BASKET_CHANGE_EVENT,
  BASKET_LIMIT,
  BASKET_OPEN_EVENT,
  clearBasket,
  compareHref,
  readBasket,
  removeRepoFromBasket,
} from '@/lib/compare-basket';

export default function CompareDock() {
  const pathname = usePathname();
  const [repos, setRepos] = useState<string[]>([]);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const sync = () => setRepos(readBasket());
    const expand = () => {
      sync();
      setExpanded(true);
    };
    sync();
    window.addEventListener(BASKET_CHANGE_EVENT, sync);
    window.addEventListener(BASKET_OPEN_EVENT, expand);
    return () => {
      window.removeEventListener(BASKET_CHANGE_EVENT, sync);
      window.removeEventListener(BASKET_OPEN_EVENT, expand);
    };
  }, []);

  const hiddenByRoute =
    pathname === '/compare' ||
    pathname.startsWith('/compare/') ||
    pathname === '/chat' ||
    pathname.startsWith('/chat/');

  if (!expanded || repos.length === 0 || hiddenByRoute) {
    return null;
  }

  return (
    <aside
      aria-label="对比篮快捷栏"
      className="fixed bottom-5 left-1/2 z-40 flex max-w-[calc(100vw-24px)] -translate-x-1/2 flex-wrap items-center gap-2.5 rounded-2xl bg-card px-3.5 py-2 shadow-float sm:flex-nowrap sm:rounded-full sm:py-2 sm:pl-4 sm:pr-3"
    >
      <span className="shrink-0 whitespace-nowrap text-[12.5px] font-medium text-foreground">
        对比篮{' '}
        <span className="font-mono text-ink-3 tabular-nums">
          {repos.length}/{BASKET_LIMIT}
        </span>
      </span>

      <div className="flex max-w-[52vw] items-center gap-1.5 overflow-x-auto">
        {repos.map((fullName) => (
          <span
            key={fullName}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-secondary px-2.5 py-1 font-mono text-[12px] text-foreground"
          >
            <RepoLogo owner={fullName} size="xs" />
            <span translate="no" className="max-w-[140px] truncate">
              {fullName}
            </span>
            <button
              type="button"
              onClick={() => removeRepoFromBasket(fullName)}
              aria-label={`移出 ${fullName}`}
              className="text-ink-3 transition-colors hover:text-destructive"
            >
              <X className="size-3" aria-hidden />
            </button>
          </span>
        ))}
      </div>

      <div className="flex shrink-0 items-center gap-1">
        <Link
          href={compareHref(repos)}
          className="btn-obsidian inline-flex h-8 items-center rounded-full px-3.5 text-[12.5px] font-medium whitespace-nowrap"
        >
          开始对比 →
        </Link>
        <button
          type="button"
          onClick={() => {
            clearBasket();
            setExpanded(false);
            toast('已清空对比篮');
          }}
          className="h-7 rounded-md px-2 text-[12px] text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
        >
          清空
        </button>
        <button
          type="button"
          onClick={() => setExpanded(false)}
          className="h-7 rounded-md px-2 text-[12px] text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
        >
          收起
        </button>
      </div>
    </aside>
  );
}
