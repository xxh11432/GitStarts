import Link from 'next/link';

import type { FacetItem } from '@/lib/types';
import { languageColor } from '@/lib/labels';
import { cn } from '@/lib/utils';

export type TagKind = 'language' | 'topic';

export interface RankTag extends FacetItem {
  kind: TagKind;
}

/**
 * 排行榜克制语言筛选胶囊 + 可折叠主题标签：去除杂乱彩虹色，保持画廊暖纸面秩序。
 */
export default function TagCloud({
  tags,
  type,
  selectedLanguage,
  selectedTopic,
}: {
  tags: RankTag[];
  type: string;
  selectedLanguage?: string;
  selectedTopic?: string;
}) {
  const languages = tags.filter((t) => t.kind === 'language').slice(0, 8);
  const topics = tags.filter((t) => t.kind === 'topic').slice(0, 24);
  const allHref = `/rank?type=${encodeURIComponent(type)}`;

  const hrefFor = (tag: RankTag) => {
    const qs = new URLSearchParams({ type });
    qs.set(tag.kind === 'language' ? 'language' : 'topic', tag.name);
    return `/rank?${qs.toString()}`;
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <Link
          href={allHref}
          aria-current={!selectedLanguage && !selectedTopic ? 'page' : undefined}
          className={cn(
            'inline-flex h-[28px] items-center rounded-full px-3 text-[12px] font-medium transition-colors',
            !selectedLanguage && !selectedTopic
              ? 'btn-obsidian'
              : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
          )}
        >
          全部语言
        </Link>
        {languages.map((tag) => {
          const active = tag.name === selectedLanguage;
          return (
            <Link
              key={`lang-${tag.name}`}
              href={active ? allHref : hrefFor(tag)}
              aria-current={active ? 'page' : undefined}
              className={cn(
                'inline-flex h-[28px] items-center gap-1.5 rounded-full px-3 text-[12px] font-medium transition-colors',
                active
                  ? 'btn-obsidian'
                  : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
              )}
            >
              <span
                aria-hidden
                className="size-[6.5px] rounded-full"
                style={{ backgroundColor: languageColor(tag.name) }}
              />
              {tag.name}
            </Link>
          );
        })}
      </div>

      {topics.length > 0 ? (
        <details className="group" open={Boolean(selectedTopic)}>
          <summary className="w-fit cursor-pointer list-none text-[12.5px] text-ink-3 transition-colors hover:text-foreground [&::-webkit-details-marker]:hidden">
            按主题标签筛选
            {selectedTopic ? `（当前：${selectedTopic}）` : ''}
            <span className="ml-1 inline-block transition-transform group-open:rotate-180">▾</span>
          </summary>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {topics.map((tag) => {
              const active = tag.name === selectedTopic;
              return (
                <Link
                  key={`topic-${tag.name}`}
                  href={active ? allHref : hrefFor(tag)}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'chip-matte transition-colors',
                    active ? 'chip-gold' : 'hover:text-foreground',
                  )}
                >
                  #{tag.name}
                  <span className="font-mono text-[10.5px] tabular-nums opacity-65">{tag.count}</span>
                </Link>
              );
            })}
          </div>
        </details>
      ) : null}
    </div>
  );
}
