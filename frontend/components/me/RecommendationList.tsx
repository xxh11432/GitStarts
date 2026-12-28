import { Star } from 'lucide-react';

import CompareAddButton from '@/components/compare/CompareAddButton';
import EmptyState from '@/components/empty-state';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { languageColor, repoDescription } from '@/lib/labels';
import type { Recommendation } from '@/lib/types';

export default function RecommendationList({ items }: { items: Recommendation[] }) {
  if (items.length === 0) {
    return (
      <EmptyState
        title="暂无个性化推荐"
        description="先在上方填写常用技术栈、关注方向与偏好，推荐位会按画像生成。"
      />
    );
  }

  return (
    <div className="grid gap-[18px] sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <article
          key={item.repo.id}
          className="surface-card surface-card-hover flex h-full flex-col px-5 pb-4 pt-[18px]"
        >
          <div className="flex-1">
            <div className="flex items-start gap-3">
              <RepoLogo owner={item.repo.owner} size="md" />
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2">
                  <RepoIdent fullName={item.repo.fullName} size="md" className="min-w-0 flex-1" />
                  <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[12px] tabular-nums text-muted-foreground">
                    <Star className="size-3 fill-gold-bright text-gold-bright" aria-hidden />
                    {item.repo.stars >= 1000
                      ? `${(item.repo.stars / 1000).toFixed(1)}k`
                      : item.repo.stars}
                  </span>
                </div>
                <p className="mt-1.5 line-clamp-2 min-h-[40px] text-[13px] leading-relaxed text-muted-foreground">
                  {repoDescription(item.repo) || '暂无简介'}
                </p>
              </div>
            </div>
            {item.reasons.length > 0 ? (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {item.reasons.map((reason) => (
                  <span key={reason} className="chip-matte chip-gold">
                    {reason}
                  </span>
                ))}
              </div>
            ) : null}
          </div>

          <div className="mt-3.5 flex items-center justify-between gap-2 border-t border-hairline pt-3 text-[11.5px] text-ink-3">
            <span className="inline-flex items-center gap-1.5">
              {item.repo.language ? (
                <>
                  <span
                    aria-hidden
                    className="size-[7px] rounded-full"
                    style={{ backgroundColor: languageColor(item.repo.language) }}
                  />
                  {item.repo.language}
                </>
              ) : (
                item.repo.category || '未分类'
              )}
            </span>
            <CompareAddButton fullName={item.repo.fullName} compact />
          </div>
        </article>
      ))}
    </div>
  );
}
