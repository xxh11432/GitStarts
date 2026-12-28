import Link from 'next/link';

import { cn } from '@/lib/utils';

const SIZE_CLASSES = {
  sm: 'text-[13px]',
  md: 'text-[13.5px]',
  lg: 'text-[15px]',
} as const;

export default function RepoIdent({
  fullName,
  size = 'md',
  external = false,
  className,
}: {
  fullName: string;
  size?: keyof typeof SIZE_CLASSES;
  external?: boolean;
  className?: string;
}) {
  const idx = fullName.indexOf('/');
  const owner = idx > -1 ? fullName.slice(0, idx) : '';
  const name = idx > -1 ? fullName.slice(idx + 1) : fullName;

  const content = (
    <>
      {owner ? (
        <>
          <span className="font-normal text-ink-3">{owner}</span>
          <span className="mx-0.5 text-ink-4">/</span>
        </>
      ) : null}
      <span className="font-medium text-foreground underline-offset-4 decoration-1 transition-colors group-hover/ident:text-gold group-hover/ident:underline">
        {name}
      </span>
    </>
  );

  const classes = cn(
    'group/ident inline-flex min-w-0 items-baseline break-all font-mono leading-[1.35] tracking-[-0.02em] text-foreground transition-colors',
    SIZE_CLASSES[size],
    className,
  );

  if (external) {
    return (
      <a
        href={`https://github.com/${fullName}`}
        target="_blank"
        rel="noopener noreferrer"
        className={classes}
        translate="no"
      >
        {content}
      </a>
    );
  }

  return (
    <Link href={`/repos/${fullName}`} className={classes} translate="no">
      {content}
    </Link>
  );
}
