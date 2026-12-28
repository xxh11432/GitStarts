'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import CompareDock from '@/components/compare/CompareDock';

const FOOTER_LINKS = [
  { href: '/repos', label: '仓库库' },
  { href: '/rank', label: '排行榜' },
  { href: '/match', label: '语义匹配' },
  { href: '/compare', label: '深度对比' },
  { href: '/me', label: '个人中心' },
];

/**
 * 全站外壳：默认带居中留白容器与底部对比篮；对话页切换为沉浸式全屏布局。
 */
export default function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const immersive = pathname === '/chat' || pathname.startsWith('/chat/');

  return (
    <>
      <main
        id="main-content"
        tabIndex={-1}
        className={
          immersive
            ? 'flex min-h-[calc(100dvh-60px)] w-full flex-1 flex-col outline-none'
            : 'mx-auto w-full max-w-container flex-1 px-4 pb-24 pt-7 outline-none sm:px-7'
        }
      >
        {children}
      </main>
      {immersive ? null : (
        <>
          <footer className="border-t border-hairline py-7 text-[12.5px] text-ink-3">
            <div className="mx-auto flex max-w-container flex-wrap items-center justify-between gap-4 px-4 sm:px-7">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <strong translate="no" className="font-semibold text-foreground">
                  GitStars
                </strong>
                <span>开源项目发现与证据对比 · 数据来源 GitHub 公开仓库、README 与 Manifest</span>
              </div>
              <nav aria-label="页脚链接" className="flex flex-wrap gap-5">
                {FOOTER_LINKS.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    className="text-muted-foreground transition-colors hover:text-foreground"
                  >
                    {item.label}
                  </Link>
                ))}
              </nav>
            </div>
          </footer>
          <CompareDock />
        </>
      )}
    </>
  );
}
