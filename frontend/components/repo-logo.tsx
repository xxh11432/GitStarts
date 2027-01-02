'use client';

import { useState } from 'react';

import { cn } from '@/lib/utils';

const SIZES = {
  xs: { box: 'size-[18px] rounded-[4px] text-[9px]', px: 18 },
  sm: { box: 'size-7 rounded-[7px] text-[11px]', px: 28 },
  md: { box: 'size-[34px] rounded-[8px] text-[12px]', px: 34 },
  lg: { box: 'size-10 rounded-[9px] text-[14px]', px: 40 },
  xl: { box: 'size-[52px] rounded-[12px] text-[18px]', px: 52 },
} as const;

export default function RepoLogo({
  owner,
  size = 'md',
  eager = false,
  offline = false,
  className,
}: {
  owner: string;
  size?: keyof typeof SIZES;
  eager?: boolean;
  offline?: boolean;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  const cleanOwner = owner.includes('/') ? owner.split('/')[0] : owner;
  const initial = (cleanOwner || '?').slice(0, 1).toUpperCase();
  const cfg = SIZES[size];

  return (
    <span
      aria-hidden
      className={cn(
        'repo-logo-frame select-none font-mono font-semibold',
        cfg.box,
        failed && 'bg-secondary text-muted-foreground',
        className,
      )}
    >
      {offline || failed || !cleanOwner ? (
        <span>{initial}</span>
      ) : (
        <img
          src={`https://github.com/${encodeURIComponent(cleanOwner)}.png?size=96`}
          alt=""
          width={cfg.px}
          height={cfg.px}
          decoding="async"
          referrerPolicy="no-referrer"
          loading={eager ? 'eager' : 'lazy'}
          fetchPriority={eager ? 'high' : undefined}
          onError={() => setFailed(true)}
          className="size-full object-cover"
        />
      )}
    </span>
  );
}
