'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Bookmark,
  Home,
  MessageSquare,
  Scale,
  Search,
  Sparkles,
  SquareArrowOutUpRight,
  Trophy,
  User,
} from 'lucide-react';

import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from '@/components/ui/command';
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';

const QUICK_LINKS = [
  { href: '/', label: '首页', hint: '总览与快捷入口', icon: Home },
  { href: '/repos', label: '仓库库', hint: '筛选与浏览全部仓库', icon: Search },
  { href: '/rank', label: '排行榜', hint: '可学榜 / Skill / 周热榜', icon: Trophy },
  { href: '/match', label: '语义匹配', hint: '自然语言找候选', icon: Sparkles },
  { href: '/compare', label: '深度对比', hint: '8 维逐格证据对比', icon: Scale },
  { href: '/chat', label: 'AI 对话', hint: '多轮检索问答', icon: MessageSquare },
  { href: '/me', label: '个人中心', hint: '配额、收藏与偏好', icon: User },
  { href: '/me/favorites', label: '我的收藏', hint: '收藏仓库与备注', icon: Bookmark },
];

export default function CommandMenuDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const [query, setQuery] = useState('');

  const go = (href: string) => {
    onOpenChange(false);
    setQuery('');
    router.push(href);
  };

  const trimmed = query.trim();
  const filteredLinks = trimmed
    ? QUICK_LINKS.filter(
        (item) =>
          item.label.toLowerCase().includes(trimmed.toLowerCase()) ||
          item.hint.toLowerCase().includes(trimmed.toLowerCase()),
      )
    : QUICK_LINKS;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="top-[14vh] translate-y-0 gap-0 overflow-hidden rounded-2xl border-0 bg-card p-0 shadow-float sm:max-w-[560px]">
        <DialogTitle className="sr-only">命令面板</DialogTitle>
        <Command shouldFilter={false} className="bg-card">
          <CommandInput
            value={query}
            onValueChange={setQuery}
            placeholder="搜索仓库名、语言或跳转页面…"
            className="text-[14px]"
          />
          <CommandList className="max-h-[360px] p-2">
            <CommandEmpty className="py-8 text-center text-[13px] text-muted-foreground">
              没有匹配结果
            </CommandEmpty>
            {trimmed ? (
              <>
                <CommandGroup heading="检索">
                  <CommandItem
                    value={`search-${trimmed}`}
                    onSelect={() => go(`/repos?q=${encodeURIComponent(trimmed)}`)}
                    className="rounded-lg px-2.5 py-2 text-[13px]"
                  >
                    <Search className="size-4 text-muted-foreground" aria-hidden />
                    <span>在仓库库中搜索 “{trimmed}”</span>
                    <CommandShortcut>↵</CommandShortcut>
                  </CommandItem>
                  <CommandItem
                    value={`match-${trimmed}`}
                    onSelect={() => go(`/match?q=${encodeURIComponent(trimmed)}`)}
                    className="rounded-lg px-2.5 py-2 text-[13px]"
                  >
                    <Sparkles className="size-4 text-muted-foreground" aria-hidden />
                    <span>用语义匹配检索 “{trimmed}”</span>
                  </CommandItem>
                </CommandGroup>
                <CommandSeparator className="my-1" />
              </>
            ) : null}
            {filteredLinks.length > 0 ? (
              <CommandGroup heading="页面">
                {filteredLinks.map((item) => {
                  const Icon = item.icon;
                  return (
                    <CommandItem
                      key={item.href}
                      value={item.label}
                      onSelect={() => go(item.href)}
                      className="rounded-lg px-2.5 py-2 text-[13px]"
                    >
                      <Icon className="size-4 text-muted-foreground" aria-hidden />
                      <span className="font-medium text-foreground">{item.label}</span>
                      <span className="ml-2 text-[12px] text-muted-foreground">{item.hint}</span>
                      <SquareArrowOutUpRight
                        className="ml-auto size-3 text-ink-3"
                        aria-hidden
                      />
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            ) : null}
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
