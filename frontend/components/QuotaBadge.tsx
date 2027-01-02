'use client';

import { useEffect, useRef, useState } from 'react';

import { Progress } from '@/components/ui/progress';
import { cn } from '@/lib/utils';
import type { Quota, QuotaView } from '@/lib/types';

function ratio(view: QuotaView): number {
  if (view.limit <= 0) {
    return 0;
  }
  return Math.min(100, Math.round((view.used / view.limit) * 100));
}

let inFlightQuota: Promise<Quota> | null = null;
let lastFetchedAt = 0;

export function loadQuota(): Promise<Quota> {
  if (inFlightQuota) {
    return inFlightQuota;
  }
  inFlightQuota = fetch('/api/quota', { credentials: 'include', cache: 'no-store' })
    .then((res) => {
      if (!res.ok) {
        throw new Error(String(res.status));
      }
      lastFetchedAt = Date.now();
      return res.json() as Promise<Quota>;
    })
    .finally(() => {
      inFlightQuota = null;
    });
  return inFlightQuota;
}

function QuotaBar({ label, view, compact }: { label: string; view: QuotaView; compact?: boolean }) {
  const percent = ratio(view);
  const nearLimit = percent >= 80;
  return (
    <div className={compact ? 'min-w-[110px]' : undefined}>
      <div className="flex items-baseline justify-between gap-2 text-[12px]">
        <span className="text-ink-3">{label}</span>
        <span className="font-mono font-medium tabular-nums text-foreground">
          {view.used} / {view.limit}
        </span>
      </div>
      <Progress
        value={percent}
        className={cn(
          'mt-1.5 h-1 rounded-full bg-secondary',
          nearLimit ? '[&>div]:bg-destructive' : '[&>div]:bg-foreground',
        )}
      />
    </div>
  );
}

export default function QuotaBadge({
  initial,
  variant = 'card',
}: {
  initial?: Quota;
  variant?: 'card' | 'inline';
}) {
  const [quota, setQuota] = useState<Quota | undefined>(initial);
  const [error, setError] = useState<string | null>(null);
  const hasInitialRef = useRef(Boolean(initial));

  useEffect(() => {
    let active = true;

    const refresh = () => {
      loadQuota()
        .then((data) => {
          if (active) {
            setQuota(data);
            setError(null);
          }
        })
        .catch(() => {
          if (active) {
            setError('额度获取失败');
          }
        });
    };

    // 服务端已注入初始额度时跳过首屏重复拉取，仅在切回页面且超过 30 秒时静默刷新
    if (!hasInitialRef.current) {
      refresh();
    } else {
      lastFetchedAt = Date.now();
    }

    const onFocus = () => {
      if (Date.now() - lastFetchedAt > 30_000) {
        refresh();
      }
    };
    window.addEventListener('focus', onFocus);
    return () => {
      active = false;
      window.removeEventListener('focus', onFocus);
    };
  }, []);

  if (!quota) {
    return (
      <div className="text-[12.5px] text-ink-3">
        {error ?? '读取今日额度中…'}
      </div>
    );
  }

  if (variant === 'inline') {
    const chatRemaining = Math.max(0, quota.chat.limit - quota.chat.used);
    const cmpRemaining = Math.max(0, quota.compare.limit - quota.compare.used);
    return (
      <p className="text-[12.5px] text-ink-3 whitespace-nowrap">
        今日剩余：对话{' '}
        <strong className="font-mono font-medium tabular-nums text-foreground">
          {chatRemaining}/{quota.chat.limit}
        </strong>
        {' · '}对比{' '}
        <strong className="font-mono font-medium tabular-nums text-foreground">
          {cmpRemaining}/{quota.compare.limit}
        </strong>
      </p>
    );
  }

  return (
    <div className="flex flex-wrap gap-6">
      <QuotaBar label="AI 对话已用" view={quota.chat} compact />
      <QuotaBar label="深度对比已用" view={quota.compare} compact />
    </div>
  );
}
