'use client';

import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';

type Mode = 'match' | 'chat' | 'repos';

const MODE_META: Record<Mode, { label: string; placeholder: string; cta: string }> = {
  match: {
    label: '精准匹配',
    placeholder: '例如：需要可 Docker Compose 自托管的中文知识库，优先 MIT 或 Apache-2.0，近期持续维护…',
    cta: '开始精准匹配 →',
  },
  chat: {
    label: 'AI 对话',
    placeholder: '例如：想练习 Spring Boot 登录鉴权和 Redis 缓存，先读哪个开源项目最合适？',
    cta: '进入 AI 对话 →',
  },
  repos: {
    label: '搜仓库',
    placeholder: '输入仓库名、语言或主题，例如 rag、mcp、spring-boot…',
    cta: '搜索仓库 →',
  },
};

const STARTERS: { mode: Mode; label: string; query: string }[] = [
  {
    mode: 'match',
    label: '中文自托管知识库',
    query: '可 Docker Compose 自托管的中文知识库，优先 MIT 或 Apache-2.0 协议',
  },
  {
    mode: 'chat',
    label: 'Agent 与 RAG 入门',
    query: '推荐能在本地跑起来的 Agent 或 RAG 入门项目，应该先读哪部分代码？',
  },
  {
    mode: 'chat',
    label: 'Spring Boot / Go 后端',
    query: '想练登录鉴权和 Redis 缓存，有哪些适合学生的 Spring Boot 或 Go 后端项目？',
  },
  {
    mode: 'repos',
    label: 'Claude Code Skill 与 MCP',
    query: 'mcp',
  },
];

export default function HomeComposer() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>('match');
  const [query, setQuery] = useState('');

  const go = (targetMode: Mode, raw: string) => {
    const text = raw.trim();
    if (targetMode === 'repos') {
      router.push(text ? `/repos?q=${encodeURIComponent(text)}` : '/repos');
      return;
    }
    if (targetMode === 'chat') {
      router.push(text ? `/chat?q=${encodeURIComponent(text)}` : '/chat');
      return;
    }
    router.push(text ? `/chat?mode=match&q=${encodeURIComponent(text)}` : '/chat?mode=match');
  };

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    go(mode, query);
  };

  const meta = MODE_META[mode];

  return (
    <>
      <form onSubmit={onSubmit} className="composer-box mx-auto mt-7 max-w-[740px] text-left">
        <label htmlFor="home-composer-input" className="sr-only">
          描述需求或搜索开源仓库
        </label>
        <textarea
          id="home-composer-input"
          rows={3}
          maxLength={4000}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder={meta.placeholder}
          className="min-h-[84px] w-full resize-none border-0 bg-transparent px-5 pb-2.5 pt-[18px] text-[14.5px] leading-[1.65] text-foreground outline-none placeholder:text-ink-3"
        />
        <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-hairline px-3.5 pb-3 pt-2.5 sm:pl-4">
          <div
            role="group"
            aria-label="查询方式"
            className="inline-flex gap-0.5 rounded-lg bg-secondary p-[3px]"
          >
            {(['match', 'chat', 'repos'] as Mode[]).map((item) => {
              const active = mode === item;
              return (
                <button
                  key={item}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setMode(item)}
                  className={
                    active
                      ? 'rounded-[6px] bg-card px-2.5 py-1 text-[12.5px] font-medium text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.06)] transition-all'
                      : 'rounded-[6px] px-2.5 py-1 text-[12.5px] font-medium text-muted-foreground transition-all hover:text-foreground'
                  }
                >
                  {MODE_META[item].label}
                </button>
              );
            })}
          </div>
          <button
            type="submit"
            className="btn-obsidian inline-flex h-[34px] shrink-0 items-center rounded-full px-4 text-[13px] font-medium whitespace-nowrap"
          >
            {meta.cta}
          </button>
        </div>
      </form>

      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
        {STARTERS.map((item) => (
          <button
            key={item.label}
            type="button"
            onClick={() => go(item.mode, item.query)}
            className="rounded-full bg-secondary/85 px-3.5 py-1.5 text-[12.5px] text-muted-foreground transition-all hover:bg-card hover:text-foreground hover:shadow-[0_1px_4px_rgba(0,0,0,0.06)]"
          >
            {item.label}
          </button>
        ))}
      </div>
    </>
  );
}
