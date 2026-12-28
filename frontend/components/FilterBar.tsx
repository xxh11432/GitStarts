'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Filter } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet';
import {
  DEPLOY_MODE_LABELS,
  DIFFICULTY_LABELS,
  languageColor,
  SKILL_KIND_LABELS,
  TRACK_LABELS,
} from '@/lib/labels';
import {
  activeFilterCount,
  hasCatalog,
  option,
  POOLS,
  reposHref,
  type RepoFilters,
} from '@/lib/repo-query';
import type { MetaResponse } from '@/lib/types';
import { cn } from '@/lib/utils';

const LICENSES = ['MIT', 'Apache-2.0', 'GPL-3.0', 'AGPL-3.0', 'BSD-3-Clause', 'MPL-2.0'];

function RailItem({
  active,
  onClick,
  children,
  count,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
  count?: number;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        'flex w-[calc(100%+20px)] -mx-2.5 items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-[13px] transition-colors',
        active
          ? 'bg-card font-medium text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.04)]'
          : 'text-muted-foreground hover:bg-secondary hover:text-foreground',
      )}
    >
      <span className="inline-flex min-w-0 items-center gap-2 truncate">{children}</span>
      {typeof count === 'number' ? (
        <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink-4">{count}</span>
      ) : null}
    </button>
  );
}

function RailGroup({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <div className="mb-1 text-[12px] font-semibold tracking-[0.01em] text-ink-3">{title}</div>
      {children}
    </div>
  );
}

export default function FilterBar({
  meta,
  current = {},
}: {
  meta: MetaResponse;
  current?: RepoFilters;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const activeCount = activeFilterCount(current);
  const catalog = hasCatalog(meta);

  function navigate(overrides: RepoFilters) {
    setOpen(false);
    router.push(reposHref({ ...current, ...overrides }));
  }

  const fields = (
    <div className="flex flex-col gap-6">
      {catalog ? (
        <RailGroup title="项目池">
          {Object.entries(POOLS).map(([value, label]) => (
            <RailItem
              key={value}
              active={(current.pool ?? 'learnable') === value}
              onClick={() =>
                navigate({
                  pool: option(POOLS, value) ?? 'all',
                  sort: value === 'frontier' ? 'stars' : current.sort,
                  order: value === 'frontier' ? 'desc' : current.order,
                  skillKind: undefined,
                  track: undefined,
                  difficulty: undefined,
                })
              }
            >
              {label}
            </RailItem>
          ))}
        </RailGroup>
      ) : null}

      {catalog && (current.pool === 'learnable' || current.pool === 'all' || !current.pool) ? (
        <RailGroup title="学习方向">
          <RailItem active={!current.track} onClick={() => navigate({ track: undefined })}>
            全部方向
          </RailItem>
          {Object.entries(TRACK_LABELS).map(([value, label]) => (
            <RailItem
              key={value}
              active={current.track === value}
              onClick={() => navigate({ track: option(TRACK_LABELS, value) })}
            >
              {label}
            </RailItem>
          ))}
        </RailGroup>
      ) : null}

      {catalog && current.pool === 'skill' ? (
        <RailGroup title="技能类型">
          <RailItem active={!current.skillKind} onClick={() => navigate({ skillKind: undefined })}>
            全部技能
          </RailItem>
          {Object.entries(SKILL_KIND_LABELS).map(([value, label]) => (
            <RailItem
              key={value}
              active={current.skillKind === value}
              onClick={() => navigate({ skillKind: option(SKILL_KIND_LABELS, value) })}
            >
              {label}
            </RailItem>
          ))}
        </RailGroup>
      ) : null}

      {meta.languages.length > 0 ? (
        <RailGroup title="主要语言">
          <RailItem active={!current.language} onClick={() => navigate({ language: undefined })}>
            全部语言
          </RailItem>
          {meta.languages.slice(0, 10).map((language) => (
            <RailItem
              key={language.slug}
              active={current.language === language.slug}
              onClick={() =>
                navigate({
                  language: current.language === language.slug ? undefined : language.slug,
                })
              }
              count={language.count}
            >
              <span
                aria-hidden
                className="size-[7px] shrink-0 rounded-full"
                style={{ backgroundColor: languageColor(language.name) }}
              />
              {language.name}
            </RailItem>
          ))}
        </RailGroup>
      ) : null}

      {meta.categories.length > 0 ? (
        <RailGroup title="领域分类">
          <Select
            value={current.category ?? 'all'}
            onValueChange={(value) => navigate({ category: value === 'all' ? undefined : value })}
          >
            <SelectTrigger aria-label="按分类筛选" className="h-9 rounded-lg border-hairline bg-card text-[13px]">
              <SelectValue placeholder="全部分类" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部分类</SelectItem>
              {meta.categories.map((category) => (
                <SelectItem key={category.slug} value={category.slug}>
                  {category.name}（{category.count}）
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </RailGroup>
      ) : null}

      {meta.platforms.length > 0 ? (
        <RailGroup title="运行平台">
          <Select
            value={current.platform ?? 'all'}
            onValueChange={(value) => navigate({ platform: value === 'all' ? undefined : value })}
          >
            <SelectTrigger aria-label="按平台筛选" className="h-9 rounded-lg border-hairline bg-card text-[13px]">
              <SelectValue placeholder="全部平台" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部平台</SelectItem>
              {meta.platforms.map((platform) => (
                <SelectItem key={platform.slug} value={platform.slug}>
                  {platform.name}（{platform.count}）
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </RailGroup>
      ) : null}

      {catalog ? (
        <div className="grid grid-cols-1 gap-3">
          {(current.pool === 'learnable' || current.pool === 'all' || !current.pool) ? (
            <div className="flex flex-col gap-1.5">
              <div className="text-[12px] font-semibold text-ink-3">学习难度</div>
              <Select
                value={current.difficulty ?? 'any'}
                onValueChange={(value) => navigate({ difficulty: option(DIFFICULTY_LABELS, value) })}
              >
                <SelectTrigger aria-label="按难度筛选" className="h-9 rounded-lg border-hairline bg-card text-[13px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="any">全部难度</SelectItem>
                  {Object.entries(DIFFICULTY_LABELS).map(([k, v]) => (
                    <SelectItem key={k} value={k}>
                      {v}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : null}

          <div className="flex flex-col gap-1.5">
            <div className="text-[12px] font-semibold text-ink-3">部署形态</div>
            <Select
              value={current.deployMode ?? 'any'}
              onValueChange={(value) => navigate({ deployMode: option(DEPLOY_MODE_LABELS, value) })}
            >
              <SelectTrigger aria-label="按部署方式筛选" className="h-9 rounded-lg border-hairline bg-card text-[13px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="any">全部形态</SelectItem>
                {Object.entries(DEPLOY_MODE_LABELS).map(([k, v]) => (
                  <SelectItem key={k} value={k}>
                    {v}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
      ) : null}

      <RailGroup title="许可证">
        <Select
          value={current.license ?? 'all'}
          onValueChange={(value) => navigate({ license: value === 'all' ? undefined : value })}
        >
          <SelectTrigger aria-label="按许可证筛选" className="h-9 rounded-lg border-hairline bg-card text-[13px]">
            <SelectValue placeholder="全部许可" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">全部许可</SelectItem>
            {current.license && !LICENSES.includes(current.license) ? (
              <SelectItem value={current.license}>{current.license}</SelectItem>
            ) : null}
            {LICENSES.map((license) => (
              <SelectItem key={license} value={license}>
                {license}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </RailGroup>

      {catalog ? (
        <Label className="flex cursor-pointer items-center justify-between gap-2 text-[13px] font-normal text-muted-foreground">
          <span>仅看 Docker Compose</span>
          <input
            type="checkbox"
            checked={current.hasDockerCompose === true}
            onChange={(event) => navigate({ hasDockerCompose: event.target.checked || undefined })}
            className="size-4 rounded accent-foreground"
          />
        </Label>
      ) : null}

      {activeCount > 0 ? (
        <button
          type="button"
          onClick={() => {
            setOpen(false);
            router.push('/repos');
          }}
          className="w-fit text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
        >
          重置全部筛选
        </button>
      ) : null}
    </div>
  );

  return (
    <>
      <div className="flex items-center gap-2 md:hidden">
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger asChild>
            <Button variant="outline" size="sm" className="rounded-lg border-hairline bg-card">
              <Filter className="size-3.5" aria-hidden />
              筛选{activeCount > 0 ? ` · ${activeCount}` : ''}
            </Button>
          </SheetTrigger>
          <SheetContent side="bottom" className="max-h-[85vh] overflow-y-auto rounded-t-2xl border-t border-hairline bg-background">
            <SheetHeader className="text-left">
              <SheetTitle className="font-serif text-[20px]">筛选条件</SheetTitle>
              <SheetDescription className="text-[12.5px]">
                按项目池、方向、语言与部署方式组合筛选
              </SheetDescription>
            </SheetHeader>
            <div className="mt-5 pb-6">{fields}</div>
          </SheetContent>
        </Sheet>
        {activeCount > 0 ? (
          <span className="text-[12.5px] text-ink-3">已应用 {activeCount} 项条件</span>
        ) : null}
      </div>

      <aside className="hidden md:block">
        <div className="sticky top-[84px] max-h-[calc(100dvh-108px)] overflow-y-auto pr-2 [scrollbar-width:thin]">
          {fields}
        </div>
      </aside>
    </>
  );
}
