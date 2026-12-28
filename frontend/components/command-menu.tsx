'use client';

import dynamic from 'next/dynamic';
import { useEffect, useState } from 'react';
import { Search } from 'lucide-react';

const CommandMenuDialog = dynamic(() => import('./command-menu-dialog'), { ssr: false });

export default function CommandMenu() {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const openMenu = () => {
    setLoaded(true);
    setOpen(true);
  };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setLoaded(true);
        setOpen((current) => !current);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <>
      <button
        type="button"
        onClick={openMenu}
        aria-label="搜索仓库或跳转页面"
        className="hidden h-8 items-center gap-2 rounded-full border border-hairline bg-card pl-3 pr-2 text-[12.5px] text-ink-3 shadow-sm transition-colors hover:border-hairline-strong hover:text-muted-foreground sm:inline-flex"
      >
        <Search className="size-3.5" aria-hidden />
        <span className="hidden lg:inline">搜索…</span>
        <kbd className="hidden rounded-full bg-secondary px-1.5 py-0.5 font-mono text-[10.5px] text-ink-3 lg:inline-flex">
          ⌘K
        </kbd>
      </button>

      <button
        type="button"
        aria-label="打开搜索"
        onClick={openMenu}
        className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground sm:hidden"
      >
        <Search className="size-4" aria-hidden />
      </button>

      {loaded ? <CommandMenuDialog open={open} onOpenChange={setOpen} /> : null}
    </>
  );
}
