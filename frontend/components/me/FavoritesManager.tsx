'use client';

import Link from 'next/link';
import { useState } from 'react';
import { Pencil, Trash2 } from 'lucide-react';

import EmptyState from '@/components/empty-state';
import RepoIdent from '@/components/repo-ident';
import RepoLogo from '@/components/repo-logo';
import { repoDescription } from '@/lib/labels';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { removeFavorite, updateFavoriteNote } from '@/lib/me';
import type { FavoriteView } from '@/lib/types';

export default function FavoritesManager({
  initialItems,
  total,
}: {
  initialItems: FavoriteView[];
  total: number;
}) {
  const [items, setItems] = useState(initialItems);
  const [totalCount, setTotalCount] = useState(total);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [pendingRemove, setPendingRemove] = useState<FavoriteView | null>(null);

  const startEdit = (item: FavoriteView) => {
    setEditingId(item.id);
    setDraft(item.note ?? '');
  };

  const saveNote = async (id: number) => {
    setBusyId(id);
    setError('');
    try {
      const updated = await updateFavoriteNote(id, draft);
      setItems((current) => current.map((item) => (item.id === id ? updated : item)));
      setEditingId(null);
      setDraft('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '备注保存失败');
    } finally {
      setBusyId(null);
    }
  };

  const remove = async (id: number) => {
    setBusyId(id);
    setError('');
    try {
      await removeFavorite(id);
      setItems((current) => current.filter((item) => item.id !== id));
      setTotalCount((current) => Math.max(0, current - 1));
      setPendingRemove(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '取消收藏失败');
    } finally {
      setBusyId(null);
    }
  };

  if (items.length === 0) {
    return (
      <EmptyState
        title="还没有收藏"
        description="去仓库详情页点击「收藏」，备注与分类会一起沉淀到这里。"
        action={
          <Link
            href="/repos"
            className="btn-obsidian inline-flex h-8 items-center rounded-full px-4 text-[12.5px] font-medium"
          >
            浏览仓库库
          </Link>
        }
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="text-[12.5px] text-ink-3">
        共 <strong className="font-mono font-medium tabular-nums text-foreground">{totalCount}</strong>{' '}
        个收藏
        {items.length < totalCount ? ` · 当前展示 ${items.length} 个` : ''}
      </p>
      {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}

      {items.map((item) => (
        <article key={item.id} className="surface-card p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex min-w-0 flex-1 items-start gap-3">
              <RepoLogo owner={item.repo.owner} size="md" />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-2">
                  <RepoIdent fullName={item.repo.fullName} size="md" />
                  {item.repo.inCatalog === false ? (
                    <span className="chip-matte">历史收录</span>
                  ) : null}
                </div>
                <p className="mt-1 text-[12px] text-ink-3">
                  {[item.repo.language, item.repo.category].filter(Boolean).join(' · ') || '未分类'}
                  {' · '}
                  <span className="font-mono tabular-nums">
                    {item.repo.stars.toLocaleString('zh-CN')} ★
                  </span>
                </p>
              </div>
            </div>
            <div className="flex shrink-0 gap-2">
              <button
                type="button"
                onClick={() => startEdit(item)}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground hover:bg-secondary"
              >
                <Pencil className="size-3" aria-hidden />
                备注
              </button>
              <button
                type="button"
                onClick={() => setPendingRemove(item)}
                disabled={busyId === item.id}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-destructive hover:bg-destructive/10 disabled:opacity-45"
              >
                <Trash2 className="size-3" aria-hidden />
                {busyId === item.id ? '处理中…' : '取消收藏'}
              </button>
            </div>
          </div>

          <p className="mt-2.5 line-clamp-2 text-[13px] leading-relaxed text-muted-foreground">
            {repoDescription(item.repo) || '暂无简介'}
          </p>

          {editingId === item.id ? (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                maxLength={500}
                placeholder="为什么收藏它？"
                className="h-9 min-w-[200px] flex-1 rounded-lg border-hairline bg-background text-[13px]"
              />
              <Button
                type="button"
                size="sm"
                onClick={() => void saveNote(item.id)}
                disabled={busyId === item.id}
                className="btn-obsidian h-9 rounded-lg px-4"
              >
                保存
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setEditingId(null)}
                className="h-9 rounded-lg border-hairline"
              >
                取消
              </Button>
            </div>
          ) : item.note ? (
            <p className="mt-3 rounded-lg bg-secondary px-3 py-2 text-[12.5px] text-foreground">
              备注：{item.note}
            </p>
          ) : null}
        </article>
      ))}

      <AlertDialog
        open={Boolean(pendingRemove)}
        onOpenChange={(open) => !open && setPendingRemove(null)}
      >
        <AlertDialogContent className="rounded-xl border-hairline bg-card">
          <AlertDialogHeader>
            <AlertDialogTitle className="font-serif text-[20px]">取消收藏这个仓库？</AlertDialogTitle>
            <AlertDialogDescription className="text-[13px] leading-relaxed">
              {pendingRemove
                ? `将从收藏中移除 ${pendingRemove.repo.fullName}，备注也会一起删除。`
                : null}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="rounded-lg border-hairline">保留</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (pendingRemove) {
                  void remove(pendingRemove.id);
                }
              }}
              className="rounded-lg bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              确认移除
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
