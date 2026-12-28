'use client';

import Link from 'next/link';
import { useState } from 'react';
import { Bookmark, LogOut, MessageSquare, Scale, Sparkles, User } from 'lucide-react';
import { toast } from 'sonner';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { logout } from '@/lib/client';

export default function UserMenu({
  nickname,
  avatarUrl,
}: {
  nickname: string;
  avatarUrl?: string;
}) {
  const [busy, setBusy] = useState(false);

  async function handleLogout() {
    setBusy(true);
    try {
      await logout();
      window.location.href = '/';
    } catch {
      toast.error('退出失败，请重试');
      setBusy(false);
    }
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={`账号菜单：${nickname}`}
          title={nickname}
          className="inline-flex size-8 shrink-0 items-center justify-center rounded-full transition-transform hover:-translate-y-[0.5px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Avatar className="size-8 rounded-full border border-hairline">
            {avatarUrl ? <AvatarImage src={avatarUrl} alt="" /> : null}
            <AvatarFallback className="btn-obsidian text-[12px] font-medium">
              {nickname.slice(0, 1)}
            </AvatarFallback>
          </Avatar>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="w-48 rounded-xl border border-hairline bg-card p-1.5 shadow-float"
      >
        <DropdownMenuLabel className="flex flex-col gap-0.5 px-2.5 py-2">
          <span className="truncate text-[13.5px] font-medium text-foreground">{nickname}</span>
          <span className="text-[11.5px] font-normal text-muted-foreground">已连接 GitHub</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator className="my-1" />
        <DropdownMenuItem asChild className="rounded-lg px-2.5 py-2 text-[13px]">
          <Link href="/me">
            <User className="size-4 text-muted-foreground" aria-hidden />
            个人中心
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="rounded-lg px-2.5 py-2 text-[13px]">
          <Link href="/me/favorites">
            <Bookmark className="size-4 text-muted-foreground" aria-hidden />
            我的收藏
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="rounded-lg px-2.5 py-2 text-[13px]">
          <Link href="/me/comparisons">
            <Scale className="size-4 text-muted-foreground" aria-hidden />
            对比记录
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="rounded-lg px-2.5 py-2 text-[13px]">
          <Link href="/me/ideas">
            <Sparkles className="size-4 text-muted-foreground" aria-hidden />
            保存的想法
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild className="rounded-lg px-2.5 py-2 text-[13px]">
          <Link href="/me/conversations">
            <MessageSquare className="size-4 text-muted-foreground" aria-hidden />
            会话历史
          </Link>
        </DropdownMenuItem>
        <DropdownMenuSeparator className="my-1" />
        <DropdownMenuItem
          onSelect={(event) => {
            event.preventDefault();
            void handleLogout();
          }}
          disabled={busy}
          className="rounded-lg px-2.5 py-2 text-[13px] text-destructive focus:bg-destructive/10 focus:text-destructive"
        >
          <LogOut className="size-4" aria-hidden />
          {busy ? '退出中…' : '退出登录'}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
