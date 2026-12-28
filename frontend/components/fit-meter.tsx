import { cn } from '@/lib/utils';

const ROWS = [
  { key: 'semantic' as const, label: '语义', color: 'bg-foreground' },
  { key: 'coverage' as const, label: '条件', color: 'bg-success' },
  { key: 'maintenance' as const, label: '维护', color: 'bg-gold-bright' },
];

export interface FitBreakdownView {
  semantic: number;
  coverage: number;
  maintenance: number;
}

export default function FitMeter({ breakdown }: { breakdown: FitBreakdownView }) {
  return (
    <dl className="flex flex-wrap items-center justify-end gap-x-3.5 gap-y-1.5">
      {ROWS.map((row) => {
        const percent = Math.round(Math.max(0, Math.min(1, breakdown[row.key])) * 100);
        return (
          <div key={row.key} className="flex items-center gap-1.5 text-[12px] text-ink-3">
            <dt>{row.label}</dt>
            <dd className="h-1 w-12 overflow-hidden rounded-full bg-secondary">
              <div className={cn('h-full rounded-full', row.color)} style={{ width: `${percent}%` }} />
            </dd>
            <dd className="font-mono tabular-nums text-muted-foreground">{percent}%</dd>
          </div>
        );
      })}
    </dl>
  );
}
