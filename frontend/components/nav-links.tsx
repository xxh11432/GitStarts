'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { cn } from '@/lib/utils';

const ITEMS = [
  { href: '/', label: '首页' },
  { href: '/repos', label: '仓库' },
  { href: '/rank', label: '榜单' },
  { href: '/match', label: '语义匹配' },
  { href: '/compare', label: '深度对比' },
  { href: '/chat', label: 'AI 对话' },
];

export default function NavLinks() {
  const pathname = usePathname();

  return (
    <div className="flex items-center gap-0.5 rounded-full border border-hairline bg-secondary/75 p-[3px]">
      {ITEMS.map((item) => {
        const active =
          pathname === item.href ||
          (item.href !== '/' && pathname.startsWith(`${item.href}/`));
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'whitespace-nowrap rounded-full px-3 py-[5px] text-[13px] font-medium transition-all',
              active
                ? 'bg-card text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)]'
                : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {item.label}
          </Link>
        );
      })}
    </div>
  );
}
