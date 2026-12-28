import Link from 'next/link';
import { notFound, redirect } from 'next/navigation';

import ConversationDeleteButton from '@/components/me/ConversationDeleteButton';
import PageHeader from '@/components/page-header';
import StreamingMarkdown from '@/components/StreamingMarkdown';
import { fetchConversation, fetchMe } from '@/lib/api';

export const dynamic = 'force-dynamic';

const MODE_LABELS: Record<string, string> = {
  chat: 'AI 对话',
  match: '语义匹配',
  compare: '深度对比',
};

function formatTime(value?: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—';
}

export default async function ConversationDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const [{ id }, me] = await Promise.all([params, fetchMe()]);
  if (!me) {
    redirect(`/login?next=/me/conversations/${id}`);
  }
  if (!/^\d+$/.test(id)) {
    notFound();
  }
  const detail = await fetchConversation(id);
  if (!detail) {
    notFound();
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={detail.conversation.title || `会话 #${detail.conversation.id}`}
        description={`${MODE_LABELS[detail.conversation.mode] ?? detail.conversation.mode} · ${
          detail.conversation.messageCount
        } 条消息 · 更新于 ${formatTime(detail.conversation.updatedAt)}`}
        actions={
          <>
            <Link
              href={`/chat?c=${detail.conversation.id}`}
              className="btn-obsidian inline-flex h-[32px] items-center rounded-full px-3.5 text-[12.5px] font-medium"
            >
              在对话中继续
            </Link>
            <Link
              href="/me/conversations"
              className="inline-flex h-[32px] items-center rounded-lg px-2.5 text-[13px] font-medium text-muted-foreground hover:text-foreground"
            >
              返回列表
            </Link>
            <ConversationDeleteButton conversationId={detail.conversation.id} />
          </>
        }
      />

      <div className="flex flex-col gap-4">
        {detail.messages.length === 0 ? (
          <p className="rounded-xl border border-dashed border-hairline-strong bg-card p-6 text-[13px] text-ink-3">
            这条会话还没有消息。
          </p>
        ) : (
          detail.messages.map((message) => {
            if (message.role === 'user') {
              return (
                <div
                  key={message.id}
                  className="max-w-[85%] self-end rounded-[14px_14px_4px_14px] bg-secondary px-4 py-3"
                >
                  <div className="mb-1 flex items-baseline justify-between gap-4 text-[11px] text-ink-3">
                    <span>提问</span>
                    <span className="font-mono">{formatTime(message.createdAt)}</span>
                  </div>
                  <p className="whitespace-pre-wrap break-words text-[14px] leading-relaxed text-foreground">
                    {message.content ?? ''}
                  </p>
                </div>
              );
            }
            if (message.role === 'tool') {
              return (
                <article key={message.id} className="rounded-lg border border-hairline bg-secondary/50 p-3.5">
                  <div className="mb-1 flex items-baseline justify-between gap-4 text-[11px] text-ink-3">
                    <span>工具调用结果</span>
                    <span className="font-mono">{formatTime(message.createdAt)}</span>
                  </div>
                  <p className="whitespace-pre-wrap break-words font-mono text-[11.5px] leading-relaxed text-muted-foreground">
                    {message.content ?? ''}
                  </p>
                </article>
              );
            }
            return (
              <article key={message.id} className="surface-card overflow-hidden">
                <div className="flex items-baseline justify-between gap-4 border-b border-hairline px-5 py-2.5 text-[12px] text-ink-3">
                  <span className="font-medium text-foreground">GitStars 回复</span>
                  <span className="font-mono">{formatTime(message.createdAt)}</span>
                </div>
                <div className="p-5">
                  <StreamingMarkdown content={message.content ?? ''} />
                </div>
              </article>
            );
          })
        )}
      </div>
    </div>
  );
}
