'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Copy, Link2, Lock, RotateCcw, Trash2 } from 'lucide-react';

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog';
import { Input } from '@/components/ui/input';
import { shareComparison } from '@/lib/compare';
import { deleteComparison, revokeComparisonShare } from '@/lib/me';

export default function ComparisonShareActions({
  comparisonId,
  initialToken,
}: {
  comparisonId: number;
  initialToken?: string;
}) {
  const router = useRouter();
  const [token, setToken] = useState(initialToken ?? '');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [deleteOpen, setDeleteOpen] = useState(false);

  const share = async () => {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const nextToken = await shareComparison(comparisonId);
      setToken(nextToken);
      setMessage('分享链接已生成');
    } catch (err) {
      setError(err instanceof Error ? err.message : '分享失败');
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await revokeComparisonShare(comparisonId);
      setToken('');
      setMessage('分享已撤销');
    } catch (err) {
      setError(err instanceof Error ? err.message : '撤销失败');
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!token) return;
    const url = `${window.location.origin}/compare/s/${token}`;
    try {
      await navigator.clipboard.writeText(url);
      setMessage('链接已复制');
    } catch {
      setError('复制失败，请手动复制链接');
    }
  };

  const remove = async () => {
    setBusy(true);
    setError('');
    try {
      await deleteComparison(comparisonId);
      router.push('/me/comparisons');
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
      setBusy(false);
    }
  };

  return (
    <section className="surface-card flex flex-col gap-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[14px] font-semibold text-foreground">分享与管理</h2>
        <span className="inline-flex items-center gap-1 text-[12px] text-ink-3">
          <Lock className="size-3" aria-hidden />
          只读链接 · 不含账号与需求原文
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {token ? (
          <>
            <Input
              readOnly
              value={`/compare/s/${token}`}
              className="h-9 min-w-[220px] flex-1 rounded-lg border-hairline bg-background font-mono text-[12px]"
            />
            <button
              type="button"
              onClick={() => void copy()}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-foreground hover:bg-secondary"
            >
              <Copy className="size-3.5" aria-hidden />
              复制链接
            </button>
            <button
              type="button"
              onClick={() => void revoke()}
              disabled={busy}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-destructive hover:bg-destructive/10 disabled:opacity-45"
            >
              <RotateCcw className="size-3.5" aria-hidden />
              撤销分享
            </button>
          </>
        ) : (
          <button
            type="button"
            onClick={() => void share()}
            disabled={busy}
            className="btn-obsidian inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-[12.5px] font-medium disabled:opacity-45"
          >
            <Link2 className="size-3.5" aria-hidden />
            {busy ? '生成中…' : '生成只读分享链接'}
          </button>
        )}

        <AlertDialog open={deleteOpen} onOpenChange={setDeleteOpen}>
          <AlertDialogTrigger asChild>
            <button
              type="button"
              disabled={busy}
              className="ml-auto inline-flex h-9 items-center gap-1.5 rounded-lg border border-hairline bg-card px-3 text-[12.5px] font-medium text-destructive hover:bg-destructive/10 disabled:opacity-45"
            >
              <Trash2 className="size-3.5" aria-hidden />
              删除这条对比
            </button>
          </AlertDialogTrigger>
          <AlertDialogContent className="rounded-xl border-hairline bg-card">
            <AlertDialogHeader>
              <AlertDialogTitle className="font-serif text-[20px]">删除这条对比记录？</AlertDialogTitle>
              <AlertDialogDescription className="text-[13px] leading-relaxed">
                删除后记录与分享链接都无法恢复。
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className="rounded-lg border-hairline">取消</AlertDialogCancel>
              <AlertDialogAction
                onClick={() => void remove()}
                className="rounded-lg bg-destructive text-destructive-foreground hover:bg-destructive/90"
              >
                确认删除
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>

      {message ? <p className="text-[12.5px] text-success">{message}</p> : null}
      {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
    </section>
  );
}
