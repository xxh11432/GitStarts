import Link from 'next/link';
import { ArrowUpRight } from 'lucide-react';

import { cn } from '@/lib/utils';

export default function PageHeader({
  title,
  description,
  meta,
  actions,
  className,
}: {
  index?: string;
  eyebrow?: string;
  title: string;
  description?: string;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <header
      className={cn(
        'flex flex-wrap items-end justify-between gap-4 border-b border-hairline pb-6',
        className,
      )}
    >
      <div className="min-w-0">
        <h1 className="break-words font-serif text-[30px] font-semibold leading-[1.2] tracking-[-0.02em] text-foreground">
          {title}
        </h1>
        {description ? (
          <p className="mt-2 max-w-[740px] text-[14px] leading-relaxed text-muted-foreground">
            {description}
          </p>
        ) : null}
        {meta ? <div className="mt-2.5 text-[12.5px] text-ink-3">{meta}</div> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function BackLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="inline-flex items-center gap-1 text-[13px] font-medium text-muted-foreground transition-colors hover:text-gold"
    >
      {children}
      <ArrowUpRight className="size-3.5" aria-hidden />
    </Link>
  );
}
