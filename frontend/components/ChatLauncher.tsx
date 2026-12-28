'use client';

import { useRouter } from 'next/navigation';
import { useState, type FormEvent } from 'react';
import { ArrowUpRight } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';

/**
 * 快捷对话入口：只负责收集问题并跳转到 AI 对话页。
 */
export default function ChatLauncher() {
  const router = useRouter();
  const [value, setValue] = useState('');

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const text = value.trim();
    if (!text) {
      return;
    }
    router.push(`/chat?q=${encodeURIComponent(text)}`);
  };

  return (
    <form onSubmit={submit} className="composer-box overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-hairline px-4 py-2">
        <label htmlFor="ask-input" className="text-[12px] font-medium text-ink-3">
          描述你的需求
        </label>
        <span className="font-mono text-[11px] tabular-nums text-ink-3">
          {value.length}/4000
        </span>
      </div>
      <Textarea
        id="ask-input"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }}
        rows={3}
        maxLength={4000}
        placeholder="例如：帮我找一个可 Docker 自托管、MIT 协议的中文全文检索知识库"
        className="min-h-[96px] resize-none rounded-lg border-0 bg-transparent px-4 py-3 text-body text-foreground shadow-none placeholder:text-ink-3 focus-visible:ring-0"
      />
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-hairline px-4 py-2.5">
        <p className="text-[12px] leading-relaxed text-ink-3">
          提交后进入 AI 对话，回答附带仓库证据，可继续追问。
        </p>
        <Button type="submit" size="sm" disabled={!value.trim()} className="btn-obsidian shrink-0 rounded-full">
          开始对话
          <ArrowUpRight className="size-3.5" aria-hidden />
        </Button>
      </div>
    </form>
  );
}
