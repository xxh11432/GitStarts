'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Check, Copy, Menu, RotateCcw, Square } from 'lucide-react';

import ChatSidebar from '@/components/chat/ChatSidebar';
import RepoMiniCard from '@/components/RepoMiniCard';
import StreamingMarkdown from '@/components/StreamingMarkdown';
import {
  ChatError,
  streamChat,
  type ChatPayloadMessage,
  type ChatQuota,
  type ChatRepo,
  type ChatStage,
} from '@/lib/chat';
import { redirectToLogin } from '@/lib/client';
import type { ConversationSummary } from '@/lib/types';

export interface ChatSeedMessage {
  role: 'user' | 'assistant';
  content: string;
  repos?: ChatRepo[];
}

interface UiMessage extends ChatSeedMessage {
  stopped?: boolean;
}

interface ChatWorkspaceProps {
  user: { nickname: string; avatarUrl?: string };
  conversations: ConversationSummary[];
  initialConversationId?: number | null;
  initialTitle?: string;
  initialMessages: ChatSeedMessage[];
  initialQuery?: string;
  initialQuota?: ChatQuota | null;
}

const STATUS_TEXT: Record<ChatStage, string> = {
  thinking: '正在分析需求…',
  calling_tool: '正在检索站内仓库档案…',
  answering: '正在整理回答…',
};

const SUGGESTIONS = [
  '帮我找一个可 Docker 自托管的中文知识库',
  '推荐两个适合练习的 Go 语言后端项目',
  '有哪些好用的 Claude Code MCP Server？',
  '适合做毕设的 Spring Boot 全栈项目',
];

function mergeRepos(current: ChatRepo[] | undefined, incoming: ChatRepo[]): ChatRepo[] {
  const merged = [...(current ?? [])];
  for (const repo of incoming) {
    if (!merged.some((item) => item.fullName === repo.fullName)) {
      merged.push(repo);
    }
  }
  return merged;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

function newTurnId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default function ChatWorkspace({
  user,
  conversations,
  initialConversationId,
  initialTitle,
  initialMessages,
  initialQuery,
  initialQuota = null,
}: ChatWorkspaceProps) {
  const [messages, setMessages] = useState<UiMessage[]>(initialMessages);
  const [input, setInput] = useState('');
  const [phase, setPhase] = useState<'idle' | 'streaming'>('idle');
  const [status, setStatus] = useState<ChatStage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [title, setTitle] = useState<string | null>(initialTitle ?? null);
  const [activeId, setActiveId] = useState<number | null>(initialConversationId ?? null);
  const [quota, setQuota] = useState<ChatQuota | null>(initialQuota);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);

  const messagesRef = useRef<UiMessage[]>(initialMessages);
  const abortRef = useRef<AbortController | null>(null);
  const turnIdRef = useRef<string | null>(null);
  const conversationIdRef = useRef<number | null>(initialConversationId ?? null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const bootedRef = useRef(false);

  const updateMessages = (next: UiMessage[]) => {
    messagesRef.current = next;
    setMessages(next);
  };

  const runTurn = async (
    text: string,
    base: UiMessage[],
    options: { persistUser?: boolean; turnId?: string } = {},
  ) => {
    const assistantIndex = base.length + 1;
    const turnId = options.turnId ?? newTurnId();
    turnIdRef.current = turnId;
    setError(null);
    setSidebarOpen(false);
    updateMessages([...base, { role: 'user', content: text }, { role: 'assistant', content: '' }]);
    setPhase('streaming');
    setStatus('thinking');
    if (conversationIdRef.current === null) {
      setTitle(text.length > 26 ? `${text.slice(0, 26)}…` : text);
    }

    const controller = new AbortController();
    abortRef.current = controller;

    const payload: ChatPayloadMessage[] = [
      ...base.map(({ role, content }) => ({ role, content })),
      { role: 'user' as const, content: text },
    ];

    try {
      await streamChat(
        {
          conversationId: conversationIdRef.current,
          messages: payload,
          turnId,
          persistUser: options.persistUser,
        },
        {
          onMeta: (meta) => {
            if (typeof meta.conversationId === 'number') {
              conversationIdRef.current = meta.conversationId;
              setActiveId(meta.conversationId);
              window.history.replaceState(null, '', `/chat?c=${meta.conversationId}`);
            }
            if (meta.quota) {
              setQuota(meta.quota);
            }
            if (meta.replay) {
              updateMessages(
                messagesRef.current.map((message, index) =>
                  index === assistantIndex
                    ? { ...message, content: '', stopped: false }
                    : message,
                ),
              );
            }
          },
          onStatus: (stage) => setStatus(stage),
          onTool: () => setStatus('calling_tool'),
          onRepos: (items) => {
            updateMessages(
              messagesRef.current.map((message, index) =>
                index === assistantIndex
                  ? { ...message, repos: mergeRepos(message.repos, items) }
                  : message,
              ),
            );
          },
          onDelta: (delta) => {
            updateMessages(
              messagesRef.current.map((message, index) =>
                index === assistantIndex
                  ? { ...message, content: message.content + delta }
                  : message,
              ),
            );
          },
          onError: (event) => setError(event.message),
        },
        controller.signal,
      );
    } catch (err) {
      if (isAbortError(err)) {
        updateMessages(
          messagesRef.current.map((message, index) =>
            index === assistantIndex ? { ...message, stopped: true } : message,
          ),
        );
      } else if (err instanceof ChatError) {
        if (err.status === 401) {
          redirectToLogin('/chat');
        } else {
          setError(err.message);
        }
      } else {
        setError('网络异常，请检查连接后重试');
      }
    } finally {
      abortRef.current = null;
      setPhase('idle');
      setStatus(null);
    }
  };

  useEffect(() => {
    if (bootedRef.current) return;
    bootedRef.current = true;
    if (!initialQuery || initialMessages.length > 0) return;
    window.history.replaceState(null, '', '/chat');
    void runTurn(initialQuery, []);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = input.trim();
    if (!text || phase === 'streaming') return;
    setInput('');
    void runTurn(text, messagesRef.current);
  };

  const stop = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setPhase('idle');
    setStatus(null);
  };

  const retry = () => {
    const current = messagesRef.current;
    let end = current.length;
    while (end > 0 && current[end - 1].role === 'assistant') {
      end -= 1;
    }
    if (end === 0 || current[end - 1].role !== 'user') return;
    const userMessage = current[end - 1];
    const persistUser = current
      .slice(end)
      .every((message) => !message.content && !message.repos?.length);
    void runTurn(userMessage.content, current.slice(0, end - 1), {
      persistUser,
      turnId: turnIdRef.current ?? undefined,
    });
  };

  const startNewChat = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    conversationIdRef.current = null;
    updateMessages([]);
    setActiveId(null);
    setTitle(null);
    setError(null);
    setInput('');
    setSidebarOpen(false);
    setPhase('idle');
    setStatus(null);
    window.history.replaceState(null, '', '/chat');
  };

  const copyAnswer = async (index: number, content: string) => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(index);
      window.setTimeout(() => setCopied(null), 1500);
    } catch {
      // 忽略剪贴板不可用
    }
  };

  const streaming = phase === 'streaming';
  const canRetry = !streaming && error !== null && messagesRef.current.some((m) => m.role === 'user');
  const remaining = quota ? (quota.remaining ?? Math.max(quota.limit - quota.used, 0)) : null;

  return (
    <div className="relative flex h-[calc(100dvh-60px)] w-full overflow-hidden">
      <aside className="hidden w-[256px] shrink-0 border-r border-hairline md:block">
        <ChatSidebar
          conversations={conversations}
          activeId={activeId}
          user={user}
          remaining={remaining}
          limit={quota?.limit ?? null}
          onNewChat={startNewChat}
        />
      </aside>

      {sidebarOpen ? (
        <div className="absolute inset-0 z-30 flex md:hidden">
          <button
            type="button"
            aria-label="关闭会话列表"
            className="absolute inset-0 bg-black/35 backdrop-blur-sm"
            onClick={() => setSidebarOpen(false)}
          />
          <div className="relative z-10 h-full w-[82%] max-w-[288px] border-r border-hairline bg-card shadow-float">
            <ChatSidebar
              conversations={conversations}
              activeId={activeId}
              user={user}
              remaining={remaining}
              limit={quota?.limit ?? null}
              onNewChat={startNewChat}
              onClose={() => setSidebarOpen(false)}
            />
          </div>
        </div>
      ) : null}

      <section className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[50px] shrink-0 items-center justify-between gap-3 border-b border-hairline px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground hover:bg-secondary hover:text-foreground md:hidden"
              aria-label="打开会话列表"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="size-4" aria-hidden />
            </button>
            <span className="truncate text-[13.5px] font-medium text-foreground">
              {title || '新对话'}
            </span>
          </div>
          <span className="hidden shrink-0 text-[12px] text-ink-3 sm:inline">
            回答仅引用站内仓库与 README 证据
          </span>
        </header>

        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-4 py-7 sm:px-6"
          aria-live="polite"
          aria-busy={streaming}
        >
          {messages.length === 0 && !streaming ? (
            <div className="mx-auto flex min-h-full max-w-[740px] flex-col items-center justify-center py-12 text-center">
              <h1 className="font-serif text-[28px] font-semibold leading-[1.3] text-foreground">
                描述你的需求，或者贴一个开源问题
              </h1>
              <p className="mt-2.5 max-w-[560px] text-[14px] leading-relaxed text-muted-foreground">
                我会调用站内仓库检索工具给出带证据的候选建议，缺少依据时会直接说明「信息不足」。
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => void runTurn(suggestion, messagesRef.current)}
                    className="rounded-full bg-secondary/85 px-3.5 py-1.5 text-[12.5px] text-muted-foreground transition-all hover:bg-card hover:text-foreground hover:shadow-[0_1px_4px_rgba(0,0,0,0.06)]"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto flex max-w-[740px] flex-col gap-7">
              {messages.map((message, index) => {
                if (message.role === 'user') {
                  return (
                    <div
                      key={index}
                      className="max-w-[82%] self-end whitespace-pre-wrap break-words rounded-[14px_14px_4px_14px] bg-secondary px-4 py-2.5 text-[14px] leading-[1.65] text-foreground"
                    >
                      {message.content}
                    </div>
                  );
                }
                const isLast = index === messages.length - 1;
                return (
                  <article key={index} className="flex flex-col gap-3">
                    <div className="flex items-center gap-2 text-[12.5px] font-semibold text-muted-foreground">
                      <img
                        src="/icon.svg"
                        alt=""
                        width={16}
                        height={16}
                        className="size-4 rounded-[4px]"
                      />
                      <span translate="no">GitStars</span>
                      {message.stopped ? <span className="font-normal text-ink-3">· 已停止</span> : null}
                    </div>

                    {message.content ? (
                      <StreamingMarkdown content={message.content} />
                    ) : streaming && isLast ? (
                      <p className="animate-pulse text-[13px] text-ink-3">
                        {STATUS_TEXT[status ?? 'thinking']}
                      </p>
                    ) : null}

                    {message.repos && message.repos.length > 0 ? (
                      <div className="mt-1 grid gap-3 sm:grid-cols-2">
                        {message.repos.map((repo) => (
                          <RepoMiniCard key={repo.fullName} repo={repo} />
                        ))}
                      </div>
                    ) : null}

                    {message.content && !streaming ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label="复制回答"
                          onClick={() => void copyAnswer(index, message.content)}
                          className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-[12px] text-ink-3 transition-colors hover:bg-secondary hover:text-foreground"
                        >
                          {copied === index ? (
                            <>
                              <Check className="size-3.5 text-success" aria-hidden />
                              已复制
                            </>
                          ) : (
                            <>
                              <Copy className="size-3.5" aria-hidden />
                              复制
                            </>
                          )}
                        </button>
                      </div>
                    ) : null}
                  </article>
                );
              })}
            </div>
          )}
        </div>

        <div className="shrink-0 px-4 pb-4 pt-2 sm:px-6">
          {error ? (
            <div className="mx-auto mb-2.5 flex max-w-[740px] flex-wrap items-center justify-between gap-2 rounded-xl border border-destructive/30 bg-destructive/5 px-3.5 py-2.5">
              <p className="text-[12.5px] text-destructive">{error}</p>
              {canRetry ? (
                <button
                  type="button"
                  onClick={retry}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-hairline bg-card px-2.5 text-[12px] font-medium text-foreground hover:bg-secondary"
                >
                  <RotateCcw className="size-3" aria-hidden />
                  重试
                </button>
              ) : null}
            </div>
          ) : null}

          <form
            onSubmit={submit}
            className="composer-box mx-auto flex max-w-[740px] items-end gap-2.5 rounded-[14px] py-2 pl-4 pr-2.5"
          >
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              rows={1}
              maxLength={4000}
              placeholder="继续追问部署细节、许可差异或切换技术栈…"
              aria-label="输入问题"
              className="field-sizing-content min-h-[34px] max-h-[140px] flex-1 resize-none border-0 bg-transparent py-1.5 text-[14px] leading-[1.55] text-foreground outline-none placeholder:text-ink-3"
            />
            {streaming ? (
              <button
                type="button"
                onClick={stop}
                aria-label="停止生成"
                className="inline-flex h-[32px] shrink-0 items-center gap-1 rounded-full border border-hairline bg-card px-3.5 text-[12.5px] font-medium text-foreground hover:bg-secondary"
              >
                <Square className="size-3 fill-current" aria-hidden />
                停止
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="btn-obsidian inline-flex h-[32px] shrink-0 items-center rounded-full px-4 text-[12.5px] font-medium disabled:opacity-40"
              >
                发送
              </button>
            )}
          </form>

          <p className="mx-auto mt-2 max-w-[740px] text-center text-[11.5px] text-ink-3">
            Enter 发送 · Shift + Enter 换行 · 许可证与部署参数请以仓库原文为准
          </p>
        </div>
      </section>
    </div>
  );
}
