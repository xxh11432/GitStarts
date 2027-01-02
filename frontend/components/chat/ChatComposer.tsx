'use client';

import { Square } from 'lucide-react';

import { modeLabels, resolveMode, type Mode } from '@/lib/turns';

export default function ChatComposer({
  input, setInput, mode, setMode, streaming, onStop, onSubmit,
}: {
  input: string;
  setInput: (value: string) => void;
  mode: Mode;
  setMode: (value: Mode) => void;
  streaming: boolean;
  onStop: () => void;
  onSubmit: (text: string) => void;
}) {
  return (
    <>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!streaming && input.trim()) onSubmit(input.trim());
        }}
        className="composer-box mx-auto flex max-w-[820px] flex-wrap items-end gap-2.5 rounded-[14px] p-2.5"
      >
        <div className="flex w-full flex-wrap items-center gap-2">
          <div role="group" aria-label="对话模式" className="inline-flex rounded-full bg-secondary p-[3px]">
            {(['auto', 'match', 'chat'] as const).map((value) => (
              <button
                key={value}
                type="button"
                aria-pressed={mode === value}
                onClick={() => setMode(value)}
                className={`rounded-full px-3 py-1.5 text-[12.5px] font-medium transition-colors ${
                  mode === value ? 'bg-card text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {modeLabels[value]}
              </button>
            ))}
          </div>
          {mode === 'auto' && input.trim() && (
            <span className="text-[12px] text-ink-3">本次 · {modeLabels[resolveMode(mode, input)]}</span>
          )}
        </div>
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
          placeholder={mode === 'match' ? '描述需求、语言、许可或部署条件…' : '描述需求，或继续追问部署、许可差异…'}
          aria-label="输入问题"
          className="field-sizing-content min-w-0 pl-1 min-h-[34px] max-h-[140px] flex-1 resize-none border-0 bg-transparent py-1.5 text-[14px] leading-[1.55] text-foreground outline-none placeholder:text-ink-3"
        />
        {streaming ? (
          <button
            type="button"
            onClick={onStop}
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
    </>
  );
}
