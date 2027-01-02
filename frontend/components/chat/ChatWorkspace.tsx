'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, Copy, Menu, RotateCcw } from 'lucide-react';

import ChatComposer from './ChatComposer';
import MatchTurnPanel from './MatchTurnPanel';
import { loadQuota } from '@/components/QuotaBadge';
import ChatSidebar from '@/components/chat/ChatSidebar';
import RepoMiniCard from '@/components/RepoMiniCard';
import StreamingMarkdown from '@/components/StreamingMarkdown';
import {
  ChatError,
  streamChat,
  type ChatQuota,
  type ChatRepo,
  type ChatStage,
} from '@/lib/chat';
import { loginHref } from '@/lib/client';
import { exampleGoal, exampleNotice } from '@/lib/guest-showcase';
import { MatchError, type Requirement } from '@match';
import { chatHistory, resolveMode, runMatch, type MatchTurn, type Mode } from '@/lib/turns';
import { MATCH_STATE_KEY, clearState, readState, writeState } from '@/lib/workbench-storage';
import type { ConversationSummary } from '@/lib/types';

export interface ChatSeedMessage {
  role: 'user' | 'assistant';
  content: string;
  repos?: ChatRepo[];
}

interface UiMessage extends ChatSeedMessage {
  stopped?: boolean;
  match?: MatchTurn;
}

interface ChatWorkspaceProps {
  authenticated: boolean;
  initialMode: Mode;
  user: { id: number; nickname: string; avatarUrl?: string } | null;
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
  authenticated,
  initialMode,
  user,
  conversations,
  initialConversationId,
  initialTitle,
  initialMessages,
  initialQuery,
  initialQuota = null,
}: ChatWorkspaceProps) {
  const [messages, setMessages] = useState<UiMessage[]>(initialMessages);
  const [mode, setMode] = useState(initialMode);
  const [expired, setExpired] = useState(false);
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
  const latestQuestion = useRef<HTMLDivElement | null>(null);
  const login = loginHref(activeId ? `/chat?c=${activeId}` : `/chat?mode=${mode}`);

  const updateMessages = (next: UiMessage[]) => {
    messagesRef.current = next;
    setMessages(next);
  };

  // 匹配接口只保存想法。在当前标签页按账号和会话分开恢复最近一次匹配，不缓存提问原文。
  const matchKey = (id: number | null) => `${MATCH_STATE_KEY}:${user?.id}:${id ?? 'new'}`;
  const rememberMatch = (index: number, id: number | null) => {
    const current = messagesRef.current;
    const match = current[index]?.match;
    if (!authenticated || !match?.done) return;
    const offset = current.slice(0, index - 1).filter((message, i) =>
      !message.match && !current[i + 1]?.match && message.content.trim(),
    ).length;
    writeState(matchKey(id), { offset, match });
  };

  const runMatching = async (index: number, structured?: Requirement) => {
    if (abortRef.current) return false;
    const controller = new AbortController();
    abortRef.current = controller;
    const previous = messagesRef.current[index].match;
    const original = structured && previous ? previous : { candidates: [] };
    const publish = (match: MatchTurn, stopped = false) => {
      if (abortRef.current !== controller) return;
      const next = [...messagesRef.current];
      next[index] = { ...next[index], match, stopped };
      updateMessages(next);
    };
    setPhase('streaming');
    publish({ ...original, stage: 'filtering', error: undefined });
    try {
      await runMatch({
        authenticated, structured, signal: controller.signal,
        text: messagesRef.current[index - 1].content,
        ideaId: previous?.ideaId,
        // 重排完成后再替换卡片，失败或取消时仍保留此前勾选。
        update: (turn) => publish(structured && !turn.done ? { ...original, stage: turn.stage, error: undefined } : turn),
      });
      if (authenticated && abortRef.current === controller) {
        rememberMatch(index, conversationIdRef.current);
        // 匹配与问答共用额度，缓存命中不会扣费，按服务端余额更新。
        void loadQuota().then(({ chat }) => {
          if (!abortRef.current) setQuota(chat);
        }).catch(() => {});
      }
      return true;
    } catch (err) {
      if (isAbortError(err)) {
        publish(original, true);
      } else {
        publish({
          ...original,
          error: err instanceof MatchError ? err.message : '匹配失败，请检查连接后重试',
          unauthorized: err instanceof MatchError && (err.status === 401 || err.code === 'unauthorized'),
        });
      }
      return false;
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setPhase('idle');
      }
    }
  };

  const runTurn = async (
    text: string,
    base: UiMessage[],
    options: { persistUser?: boolean; turnId?: string; mode?: Mode } = {},
  ) => {
    if (abortRef.current) return;
    const assistantIndex = base.length + 1;
    const matching = resolveMode(options.mode ?? mode, text) === 'match';
    setError(null);
    setExpired(false);
    setSidebarOpen(false);
    updateMessages([...base, { role: 'user', content: text }, { role: 'assistant', content: '' }]);
    if (base.length === 0) setTitle(text.length > 26 ? `${text.slice(0, 26)}…` : text);
    if (matching) {
      await runMatching(assistantIndex);
      return;
    }

    const updateAnswer = (changes: Partial<UiMessage>) => {
      const next = [...messagesRef.current];
      next[assistantIndex] = { ...next[assistantIndex], ...changes };
      updateMessages(next);
    };

    if (!authenticated) {
      const latest = base.findLast((message) => message.match?.done)?.match;
      const names = latest?.candidates.slice(0, 2).map((item) => item.repo.fullName).join(' 和 ');
      updateAnswer({
        content: `**示例回答**\n\n以团队知识库为例，可以先用同一批中文文档测试${names || '两个候选项目'}，检查表格能否正确解析、答案能否回溯原文。\n\n${names
          ? '在上方勾选两个候选，点击「直接深度对比」查看示例矩阵。'
          : '切换到「精准匹配」即可体验候选筛选和条件重排。'}`,
      });
      return;
    }

    const turnId = options.turnId ?? newTurnId();
    turnIdRef.current = turnId;
    setPhase('streaming');
    setStatus('thinking');
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamChat(
        {
          conversationId: conversationIdRef.current,
          messages: chatHistory(base, text),
          turnId,
          persistUser: options.persistUser,
        },
        {
          onMeta: (meta) => {
            if (typeof meta.conversationId === 'number') {
              if (!conversationIdRef.current) {
                const index = base.findLastIndex((item) => item.match?.done);
                if (index >= 0) {
                  rememberMatch(index, meta.conversationId);
                  clearState(matchKey(null));
                }
              }
              conversationIdRef.current = meta.conversationId;
              setActiveId(meta.conversationId);
              const url = new URL(window.location.href);
              url.searchParams.set('c', String(meta.conversationId));
              window.history.replaceState(null, '', url);
            }
            if (meta.quota) setQuota(meta.quota);
            if (meta.replay) updateAnswer({ content: '', stopped: false });
          },
          onStatus: setStatus,
          onTool: () => setStatus('calling_tool'),
          onRepos: (items) => updateAnswer({ repos: mergeRepos(messagesRef.current[assistantIndex].repos, items) }),
          onDelta: (delta) => updateAnswer({ content: messagesRef.current[assistantIndex].content + delta }),
          onError: (event) => {
            setError(event.message);
            setExpired(event.code === 'unauthorized');
          },
        },
        controller.signal,
        { redirectOnUnauthorized: false },
      );
    } catch (err) {
      if (abortRef.current !== controller) return;
      if (isAbortError(err)) {
        updateAnswer({ stopped: true });
      } else if (err instanceof ChatError) {
        setExpired(err.status === 401);
        setError(err.message);
      } else {
        setError('网络异常，请检查连接后重试');
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setPhase('idle');
        setStatus(null);
      }
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const url = new URL(window.location.href);
      if (url.searchParams.has('q')) {
        url.searchParams.delete('q');
        window.history.replaceState(null, '', url);
      }
      let seed: UiMessage[] = initialMessages;
      if (authenticated && (initialConversationId || (initialMode === 'match' && !initialQuery))) {
        const cached = readState<{ offset: number; match: MatchTurn }>(matchKey(initialConversationId ?? null));
        if (cached?.match?.done && cached.match.requirement && Array.isArray(cached.match.candidates)) {
          seed = [...initialMessages];
          seed.splice(cached.offset, 0,
            { role: 'user', content: cached.match.requirement.goal || '上次选型需求' },
            { role: 'assistant', content: '', match: cached.match },
          );
          updateMessages(seed);
        }
      }
      if (initialQuery) void runTurn(initialQuery, seed);
    }, 0);
    return () => {
      window.clearTimeout(timer);
      abortRef.current?.abort();
      abortRef.current = null;
    };
    // URL 初值变化时服务端通过 key 重置工作台。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const lastMessage = messages.at(-1);
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    if (lastMessage?.match) {
      latestQuestion.current?.scrollIntoView({ block: 'start' });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages.length, lastMessage?.content, lastMessage?.repos]);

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
      mode: 'chat',
      persistUser,
      turnId: turnIdRef.current ?? undefined,
    });
  };

  const startNewChat = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    if (authenticated && !conversationIdRef.current) clearState(matchKey(null));
    conversationIdRef.current = null;
    updateMessages([]);
    setActiveId(null);
    setMode('auto');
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

  const sidebarProps = {
    conversations, activeId, user, remaining, limit: quota?.limit ?? null,
    onNewChat: startNewChat, busy: streaming,
    onScenario: (text: string) => {
      setMode('match');
      void runTurn(text, messagesRef.current, { mode: 'match' });
    },
  };

  return (
    <div className="relative flex h-[calc(100dvh-60px)] w-full overflow-hidden">
      <aside className="hidden w-[256px] shrink-0 border-r border-hairline md:block">
        <ChatSidebar {...sidebarProps} />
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
            <ChatSidebar {...sidebarProps} onClose={() => setSidebarOpen(false)} />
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
          {authenticated ? (
            <span className="hidden shrink-0 text-[12px] text-ink-3 sm:inline">回答仅引用站内仓库与 README 证据</span>
          ) : (
            <span className="chip-matte shrink-0 rounded-full px-3 py-1">无状态体验 · 仅当前页面有效</span>
          )}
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
                {authenticated
                  ? '精准匹配会提取条件并筛选仓库。切换到自由追问，继续了解候选的部署与许可。'
                  : `${exampleNotice}。以下体验以团队知识库为例。`}
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {(authenticated ? SUGGESTIONS : [exampleGoal, '找一个支持工作流的开源知识库', '如何评估中文文档问答质量？']).map((suggestion) => (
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
            <div className="mx-auto flex max-w-[960px] flex-col gap-7">
              {messages.map((message, index) => {
                if (message.role === 'user') {
                  return (
                    <div
                      key={index}
                      ref={index === messages.length - 2 ? latestQuestion : undefined}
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
                      <span className="font-normal text-ink-3">{message.match ? '精准匹配' : '自由追问'}</span>
                      {message.stopped ? <span className="font-normal text-ink-3">· 已停止</span> : null}
                    </div>

                    {!authenticated && (
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-secondary/70 px-3 py-2 text-[12.5px]">
                        <strong className="font-medium text-gold">{exampleNotice}</strong>
                        <a className="rounded-full border border-hairline bg-card px-3 py-1 hover:text-gold" href={login}>
                          登录 GitHub 开启实时 AI 检索与历史保存
                        </a>
                      </div>
                    )}
                    {message.match ? (
                      <MatchTurnPanel
                        turn={message.match}
                        busy={streaming}
                        example={!authenticated}
                        login={login}
                        onRun={(draft) => runMatching(index, draft)}
                      />
                    ) : message.content ? (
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
              {expired && <a href={login} className="text-[13px] text-gold underline">登录 GitHub</a>}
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

          <ChatComposer
            input={input}
            setInput={setInput}
            mode={mode}
            setMode={setMode}
            streaming={streaming}
            onStop={() => abortRef.current?.abort()}
            onSubmit={(text) => {
              setInput('');
              void runTurn(text, messagesRef.current);
            }}
          />
        </div>
      </section>
    </div>
  );
}
