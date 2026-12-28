import Link from 'next/link';

export default function SectionHeading({
  title,
  subtitle,
  count,
  href,
  actionLabel = '查看全部',
}: {
  index?: string;
  title: string;
  subtitle?: string;
  count?: number;
  href?: string;
  actionLabel?: string;
}) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="font-serif text-[22px] font-semibold leading-[1.3] tracking-[-0.015em] text-foreground">
          {title}
        </h2>
        {typeof count === 'number' ? (
          <span className="font-mono text-[12px] tabular-nums text-ink-3">{count}</span>
        ) : null}
        {subtitle ? (
          <span className="text-[13px] font-normal text-ink-3">{subtitle}</span>
        ) : null}
      </div>
      {href ? (
        <Link
          href={href}
          className="inline-flex items-center gap-1 whitespace-nowrap text-[13px] font-medium text-muted-foreground transition-colors hover:text-gold"
        >
          {actionLabel} →
        </Link>
      ) : null}
    </div>
  );
}
