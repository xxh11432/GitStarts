'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';

import {
  BASKET_CHANGE_EVENT,
  BASKET_LIMIT,
  compareHref,
  readBasket,
  toggleRepoInBasket,
} from '@/lib/compare-basket';
import { cn } from '@/lib/utils';

/**
 * 加入对比篮：写入本地篮子并展开全站底部对比栏，不跳转页面。
 */
export default function CompareAddButton({
  fullName,
  ideaId,
  compact = false,
  className,
}: {
  fullName: string;
  ideaId?: number | null;
  compact?: boolean;
  className?: string;
}) {
  const router = useRouter();
  const [inBasket, setInBasket] = useState(false);

  useEffect(() => {
    const sync = () => setInBasket(readBasket().includes(fullName));
    sync();
    window.addEventListener(BASKET_CHANGE_EVENT, sync);
    return () => {
      window.removeEventListener(BASKET_CHANGE_EVENT, sync);
    };
  }, [fullName]);

  const onClick = (event: React.MouseEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const added = toggleRepoInBasket(fullName);
    const repos = readBasket();
    if (!added) {
      toast(`${fullName} 已移出对比篮`);
      return;
    }
    toast(`已加入对比篮（${repos.length}/${BASKET_LIMIT}）`, {
      action: {
        label: '去对比',
        onClick: () => router.push(compareHref(repos, ideaId)),
      },
    });
  };

  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={inBasket}
      className={cn(
        'inline-flex shrink-0 items-center justify-center whitespace-nowrap border font-medium transition-colors',
        compact
          ? 'h-[26px] rounded-[6px] px-2.5 text-[12px]'
          : 'h-[30px] rounded-lg px-3 text-[12.5px]',
        inBasket
          ? 'btn-active-gold'
          : 'border-hairline bg-card text-foreground hover:border-hairline-strong hover:bg-secondary',
        className,
      )}
    >
      {compact ? (inBasket ? '已选' : '+ 对比') : inBasket ? '已在对比篮' : '+ 加入对比'}
    </button>
  );
}
