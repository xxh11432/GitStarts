'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Bookmark, History, Home, Menu, MessageSquare, Scale, Sparkles, Trophy, User } from 'lucide-react';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';
import { cn } from '@/lib/utils';
import LoginButton from './LoginButton';

const LINKS = [
  { href: '/', label: '首页', icon: Home },
  { href: '/repos', label: '仓库', icon: Bookmark },
  { href: '/rank', label: '榜单', icon: Trophy },
  { href: '/match', label: '语义匹配', icon: Sparkles },
  { href: '/compare', label: '深度对比', icon: Scale },
  { href: '/chat', label: 'AI 对话', icon: MessageSquare },
];

const ACCOUNT_LINKS = [
  { href: '/me', label: '个人中心', icon: User },
  { href: '/me/favorites', label: '我的收藏', icon: Bookmark },
  { href: '/me/comparisons', label: '对比记录', icon: History },
  { href: '/me/conversations', label: '会话历史', icon: MessageSquare },
];

export default function MobileNav({
  authenticated,
  nickname,
  avatarUrl,
}: {
  authenticated: boolean;
  nickname?: string;
  avatarUrl?: string;
}) {
  const pathname = usePathname();

  return (
    <Sheet>
      <SheetTrigger asChild>
        <button
          type="button"
          className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground md:hidden"
          aria-label="打开菜单"
        >
          <Menu className="size-4" aria-hidden />
        </button>
      </SheetTrigger>
      <SheetContent side="left" className="w-[86%] max-w-sm border-r border-hairline bg-card">
        <SheetHeader className="text-left">
          <SheetTitle className="flex items-center gap-2 text-[16px] font-semibold">
            <img src="/icon.svg" alt="" width={22} height={22} className="size-[22px] rounded-[5px]" />
            <span translate="no">GitStars</span>
          </SheetTitle>
          <SheetDescription className="text-[12.5px] text-muted-foreground">
            开源项目发现与证据对比
          </SheetDescription>
        </SheetHeader>

        <div className="mt-6 flex flex-col gap-6">
          <nav className="flex flex-col gap-1" aria-label="移动端主导航">
            {LINKS.map((item) => {
              const Icon = item.icon;
              const active =
                pathname === item.href ||
                (item.href !== '/' && pathname.startsWith(`${item.href}/`));
              return (
                <SheetClose asChild key={item.href}>
                  <Link
                    href={item.href}
                    className={cn(
                      'flex items-center gap-3 rounded-lg px-3 py-2.5 text-[14px] font-medium transition-colors',
                      active
                        ? 'bg-secondary text-foreground'
                        : 'text-muted-foreground hover:bg-secondary/70 hover:text-foreground',
                    )}
                  >
                    <Icon className="size-4" aria-hidden />
                    {item.label}
                  </Link>
                </SheetClose>
              );
            })}
          </nav>

          {authenticated ? (
            <div className="border-t border-hairline pt-4">
              <div className="mb-3 flex items-center gap-3 px-2">
                <Avatar className="size-8 rounded-full border border-hairline">
                  {avatarUrl ? <AvatarImage src={avatarUrl} alt="" /> : null}
                  <AvatarFallback className="btn-obsidian text-[12px] font-medium">
                    {(nickname ?? '我').slice(0, 1)}
                  </AvatarFallback>
                </Avatar>
                <div className="min-w-0">
                  <p className="truncate text-[13.5px] font-medium text-foreground">
                    {nickname ?? 'GitHub 用户'}
                  </p>
                  <p className="text-[12px] text-muted-foreground">已登录 GitHub</p>
                </div>
              </div>
              <nav className="flex flex-col gap-1" aria-label="账号导航">
                {ACCOUNT_LINKS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <SheetClose asChild key={item.href}>
                      <Link
                        href={item.href}
                        className="flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] text-muted-foreground transition-colors hover:bg-secondary/70 hover:text-foreground"
                      >
                        <Icon className="size-4" aria-hidden />
                        {item.label}
                      </Link>
                    </SheetClose>
                  );
                })}
              </nav>
            </div>
          ) : (
            <div className="border-t border-hairline pt-4">
              <LoginButton next={pathname} className="w-full" />
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
