'use client';

import Link from 'next/link';
import { X } from 'lucide-react';

import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import { cn } from '@/lib/utils';
import type { ConversationSummary } from '@/lib/types';

function groupByDate(items: ConversationSummary[]) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const yesterday = today - 86_400_000;
  const buckets: { label: string; items: ConversationSummary[] }[] = [
    { label: '今天', items: [] },
    { label: '昨天', items: [] },
    { label: '更早', items: [] },
  ];
  for (const item of items) {
    const time = item.updatedAt ? new Date(item.updatedAt).getTime() : 0;
    const index = time >= today ? 0 : time >= yesterday ? 1 : 2;
    buckets[index].items.push(item);
  }
  return buckets.filter((bucket) => bucket.items.length > 0);
}

function formatShortTime(value?: string): string {
  if (!value) return '';
  return value.slice(5, 16).replace('T', ' ');
}

export default function ChatSidebar({
  conversations,
  activeId,
  user,
  remaining,
  limit,
  onNewChat,
  onClose,
}: {
  conversations: ConversationSummary[];
  activeId?: number | null;
  user: { nickname: string; avatarUrl?: string };
  remaining: number | null;
  limit: number | null;
  onNewChat: () => void;
  onClose?: () => void;
}) {
  const groups = groupByDate(conversations);

  return (
    <div className="flex h-full min-h-0 flex-col bg-card/70 p-3.5">
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onNewChat}
          className="btn-obsidian inline-flex h-9 flex-1 items-center justify-center rounded-full text-[13px] font-medium"
        >
          + 新建对话
        </button>
        {onClose ? (
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭会话列表"
            className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground hover:bg-secondary hover:text-foreground"
          >
            <X className="size-4" aria-hidden />
          </button>
        ) : null}
      </div>

      <nav className="mt-3 flex-1 overflow-y-auto pr-1 [scrollbar-width:thin]" aria-label="会话历史">
        {groups.length === 0 ? (
          <p className="px-2 py-8 text-center text-[12.5px] leading-relaxed text-ink-3">
            还没有历史会话，先问一句。
          </p>
        ) : (
          groups.map((group) => (
            <div key={group.label} className="mb-3">
              <p className="px-2 pb-1 text-[11.5px] font-medium text-ink-3">{group.label}</p>
              <ul className="flex flex-col gap-0.5">
                {group.items.map((item) => {
                  const active = item.id === activeId;
                  return (
                    <li key={item.id}>
                      <Link
                        href={`/chat?c=${item.id}`}
                        onClick={onClose}
                        aria-current={active ? 'page' : undefined}
                        className={cn(
                          'block rounded-lg px-2.5 py-2 text-[13px] transition-colors',
                          active
                            ? 'bg-card font-medium text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.05)]'
                            : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
                        )}
                      >
                        <div className="truncate">{item.title || `会话 #${item.id}`}</div>
                        {item.updatedAt ? (
                          <div className="mt-0.5 font-mono text-[11px] font-normal text-ink-3">
                            {formatShortTime(item.updatedAt)}
                          </div>
                        ) : null}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))
        )}
      </nav>

      <div className="flex flex-col gap-2.5 border-t border-hairline pt-3">
        {remaining !== null && limit !== null ? (
          <div className="px-1 text-[12px] text-ink-3">
            今日对话剩余{' '}
            <strong className="font-mono font-medium tabular-nums text-foreground">
              {remaining} / {limit}
            </strong>{' '}
            次
          </div>
        ) : null}
        <Link
          href="/me"
          className="flex items-center gap-2.5 rounded-lg px-1.5 py-1.5 transition-colors hover:bg-secondary"
        >
          <Avatar className="size-7 rounded-full border border-hairline">
            {user.avatarUrl ? <AvatarImage src={user.avatarUrl} alt="" /> : null}
            <AvatarFallback className="btn-obsidian text-[11px] font-medium">
              {user.nickname.slice(0, 1)}
            </AvatarFallback>
          </Avatar>
          <span className="truncate text-[13px] font-medium text-foreground">{user.nickname}</span>
        </Link>
      </div>
    </div>
  );
}
