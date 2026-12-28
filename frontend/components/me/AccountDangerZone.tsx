'use client';

import { useState } from 'react';
import { Trash2 } from 'lucide-react';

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
import { deleteAccount } from '@/lib/me';

export default function AccountDangerZone() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const remove = async () => {
    setBusy(true);
    setError('');
    try {
      await deleteAccount();
      window.location.href = '/';
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
      setBusy(false);
    }
  };

  return (
    <section className="rounded-xl border border-destructive/25 bg-destructive/[0.04] p-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-[14px] font-semibold text-destructive">注销账号与数据</h2>
          <p className="mt-1 max-w-xl text-[12.5px] leading-relaxed text-muted-foreground">
            将清理邮箱和 GitHub 绑定、收藏、想法、对比记录、会话历史、画像与用量数据，操作不可恢复。
          </p>
        </div>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <button
              type="button"
              disabled={busy}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-destructive px-3.5 text-[12.5px] font-medium text-destructive-foreground transition-opacity hover:opacity-90 disabled:opacity-45"
            >
              <Trash2 className="size-3.5" aria-hidden />
              {busy ? '清理中…' : '删除我的账号与数据'}
            </button>
          </AlertDialogTrigger>
          <AlertDialogContent className="rounded-xl border-hairline bg-card">
            <AlertDialogHeader>
              <AlertDialogTitle className="font-serif text-[20px]">确认永久删除账号？</AlertDialogTitle>
              <AlertDialogDescription className="text-[13px] leading-relaxed">
                删除账号会永久清除邮箱和 GitHub 绑定、收藏、想法、对比、会话与画像，且无法恢复。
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
      {error ? <p className="mt-3 text-[12.5px] text-destructive">{error}</p> : null}
    </section>
  );
}
