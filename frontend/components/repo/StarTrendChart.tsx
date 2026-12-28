import type { RepoHistoryPoint } from '@/lib/types';

function formatCompact(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);
}

export default function StarTrendChart({ points }: { points: RepoHistoryPoint[] }) {
  if (points.length < 2) {
    return (
      <div className="surface-card flex min-h-[120px] items-center justify-center px-5 py-8 text-[13px] text-ink-3">
        快照数据累计中（需要至少 2 天记录才能绘制走势）
      </div>
    );
  }

  let min = points[0].stars;
  let max = points[0].stars;
  for (let i = 1; i < points.length; i += 1) {
    const s = points[i].stars;
    if (s < min) min = s;
    if (s > max) max = s;
  }
  const span = max - min || 1;
  const coords = points.map((p, i) => [
    Math.round((i / (points.length - 1)) * 680) + 54,
    Math.round(138 - ((p.stars - min) / span) * 104),
  ]);

  let d = `M ${coords[0][0]} ${coords[0][1]}`;
  for (let i = 1; i < coords.length; i += 1) {
    const cx = ((coords[i - 1][0] + coords[i][0]) / 2).toFixed(1);
    d += ` C ${cx} ${coords[i - 1][1]}, ${cx} ${coords[i][1]}, ${coords[i][0]} ${coords[i][1]}`;
  }
  const area = `${d} L ${coords[coords.length - 1][0]} 148 L ${coords[0][0]} 148 Z`;
  const midIdx = Math.floor((points.length - 1) / 2);
  const delta = points[points.length - 1].stars - points[0].stars;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-serif text-[20px] font-semibold text-foreground">
          近 30 天 Star 累计走势
        </h2>
        <span className="text-[12.5px] text-ink-3">
          每日快照 · 区间净增{' '}
          <strong className="font-mono font-medium tabular-nums text-success">
            {delta >= 0 ? `+${delta.toLocaleString('zh-CN')}` : delta.toLocaleString('zh-CN')}
          </strong>
        </span>
      </div>
      <div className="surface-card px-5 py-4">
        <svg
          viewBox="0 0 760 174"
          className="block w-full"
          role="img"
          aria-label={`近 ${points.length} 天 Star 累计走势，起点 ${points[0].stars}，终点 ${points[points.length - 1].stars}`}
        >
          <defs>
            <linearGradient id="gs-trend-grad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="hsl(var(--gold-bright))" stopOpacity="0.22" />
              <stop offset="100%" stopColor="hsl(var(--gold-bright))" stopOpacity="0" />
            </linearGradient>
          </defs>
          <line
            x1="54"
            y1="34"
            x2="734"
            y2="34"
            stroke="var(--hairline)"
            strokeDasharray="3 4"
          />
          <line
            x1="54"
            y1="86"
            x2="734"
            y2="86"
            stroke="var(--hairline)"
            strokeDasharray="3 4"
          />
          <line x1="54" y1="138" x2="734" y2="138" stroke="var(--hairline)" />
          <path d={area} fill="url(#gs-trend-grad)" />
          <path
            d={d}
            fill="none"
            stroke="hsl(var(--gold-bright))"
            strokeWidth="2"
            strokeLinecap="round"
          />
          {points.length <= 35
            ? coords.map((pt, i) => (
                <circle
                  key={points[i].date}
                  cx={pt[0]}
                  cy={pt[1]}
                  r="2.6"
                  fill="hsl(var(--card))"
                  stroke="hsl(var(--gold-bright))"
                  strokeWidth="1.6"
                />
              ))
            : null}
          <text
            x="44"
            y="38"
            textAnchor="end"
            fill="var(--ink-3)"
            fontSize="11"
            fontFamily="var(--font-mono)"
          >
            {formatCompact(max)}
          </text>
          <text
            x="44"
            y="142"
            textAnchor="end"
            fill="var(--ink-3)"
            fontSize="11"
            fontFamily="var(--font-mono)"
          >
            {formatCompact(min)}
          </text>
          <text
            x="54"
            y="164"
            fill="var(--ink-3)"
            fontSize="11"
            fontFamily="var(--font-mono)"
          >
            {points[0].date.slice(5)}
          </text>
          <text
            x="394"
            y="164"
            textAnchor="middle"
            fill="var(--ink-3)"
            fontSize="11"
            fontFamily="var(--font-mono)"
          >
            {points[midIdx].date.slice(5)}
          </text>
          <text
            x="734"
            y="164"
            textAnchor="end"
            fill="var(--ink-3)"
            fontSize="11"
            fontFamily="var(--font-mono)"
          >
            {points[points.length - 1].date.slice(5)}
          </text>
        </svg>
      </div>
    </div>
  );
}
