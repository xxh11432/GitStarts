import { redirect } from 'next/navigation';

import ChatWorkspace, { type ChatSeedMessage } from '@/components/chat/ChatWorkspace';
import { fetchConversation, fetchMe, fetchMyConversations } from '@/lib/api';
import type { ChatRepo } from '@/lib/chat';
import type { ConversationSummary } from '@/lib/types';

export const dynamic = 'force-dynamic';

interface PageProps {
  searchParams: Promise<{ q?: string | string[]; c?: string | string[] }>;
}

export default async function ChatPage({ searchParams }: PageProps) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);
  const initialQuery = typeof sp.q === 'string' ? sp.q.slice(0, 4000) : '';

  if (!me) {
    const next = initialQuery ? `/chat?q=${encodeURIComponent(initialQuery)}` : '/chat';
    redirect(`/login?next=${encodeURIComponent(next)}`);
  }

  const rawConversationId = typeof sp.c === 'string' ? sp.c : '';
  const conversationId = /^\d+$/.test(rawConversationId) ? Number(rawConversationId) : null;

  const [conversations, detail] = await Promise.all([
    fetchMyConversations(1, 40),
    conversationId ? fetchConversation(conversationId) : Promise.resolve(null),
  ]);

  // 仅投影客户端侧栏所需的字段，减少 RSC 序列化体积
  const projectedConversations: ConversationSummary[] = (conversations?.items ?? []).map((item) => ({
    id: item.id,
    title: item.title,
    mode: item.mode,
    messageCount: item.messageCount,
    updatedAt: item.updatedAt,
  }));

  const initialMessages: ChatSeedMessage[] = (detail?.messages ?? [])
    .filter((message) => message.role === 'user' || message.role === 'assistant')
    .map((message) => ({
      role: message.role as 'user' | 'assistant',
      content: message.content ?? '',
      repos: Array.isArray(message.refs) ? (message.refs as ChatRepo[]) : undefined,
    }))
    .filter((message) => message.content.trim().length > 0);

  return (
    <ChatWorkspace
      key={`${detail?.conversation.id ?? 'new'}-${initialQuery ? 'q' : 'idle'}`}
      user={{ nickname: me.nickname ?? 'GitHub 用户', avatarUrl: me.avatarUrl }}
      conversations={projectedConversations}
      initialConversationId={detail?.conversation.id ?? null}
      initialTitle={detail?.conversation.title}
      initialMessages={initialMessages}
      initialQuery={initialQuery}
      initialQuota={{
        used: me.quota.chat.used,
        limit: me.quota.chat.limit,
        remaining: Math.max(me.quota.chat.limit - me.quota.chat.used, 0),
      }}
    />
  );
}
