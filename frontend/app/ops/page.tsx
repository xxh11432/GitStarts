import Link from 'next/link';
import { redirect } from 'next/navigation';

import PageHeader from '@/components/page-header';
import { fetchMe, fetchOpsMetrics } from '@/lib/api';
import type { OpsBudgetAlert, OpsMetricsDay } from '@/lib/types';

export const dynamic = 'force-dynamic';

const ALERT_LABELS: Record<string, string> = {
  daily_tokens_exceeded: '日 Token 超出预算',
  daily_compares_exceeded: '日对比次数超出预算',
  p95_chat_exceeded: '对话 P95 超出阈值',
  p95_match_exceeded: '匹配 P95 超出阈值',
  p95_compare_exceeded: '对比 P95 超出阈值',
};

function formatNumber(value: number): string {
  return value.toLocaleString('zh-CN');
}

function formatLatency(value?: number): string {
  return value === undefined ? '—' : `${(value / 1000).toFixed(1)}s`;
}

function formatAlert(alert: OpsBudgetAlert): string {
  return `${ALERT_LABELS[alert.code] ?? alert.code}：${alert.day} 实际 ${formatNumber(alert.value)}，阈值 ${formatNumber(alert.threshold)}`;
}

function DayRow({ row }: { row: OpsMetricsDay }) {
  return (
    <tr className="border-b border-hairline last:border-b-0 hover:bg-card/75">
      <th scope="row" className="py-3 pl-1 pr-4 text-left font-mono text-[12.5px] font-normal text-ink-3">
        {row.day}
      </th>
      <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">{formatNumber(row.requests)}</td>
      <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">{formatNumber(row.chatCount)}</td>
      <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">{formatNumber(row.matchCount)}</td>
      <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">{formatNumber(row.compareCount)}</td>
      <td className="px-3 py-3 text-right font-mono text-[13px] tabular-nums">
        {formatNumber(row.tokensIn + row.tokensOut)}
      </td>
      <td className="px-3 py-3 text-right font-mono text-[12.5px] tabular-nums text-muted-foreground">
        {formatLatency(row.p95ByKind.chat)} / {formatLatency(row.p95ByKind.match)} /{' '}
        {formatLatency(row.p95ByKind.compare)}
      </td>
      <td className="px-3 py-3 pr-1 text-right font-mono text-[13px] tabular-nums">{formatNumber(row.errors)}</td>
    </tr>
  );
}

export default async function OpsPage() {
  const me = await fetchMe();
  if (!me) {
    redirect('/login?next=/ops');
  }

  const metrics = await fetchOpsMetrics(7);
  if (!metrics) {
    return (
      <div className="mx-auto max-w-2xl py-10 flex flex-col gap-5">
        <PageHeader title="成本看板" description="运维指标与预算告警仅对白名单账号开放。" />
        <p className="text-[14px] text-muted-foreground">
          当前账号（{me.nickname ?? `#${me.id}`}）不在 OPS_GITHUB_LOGINS 白名单内。
        </p>
        <Link href="/me" className="w-fit text-[13.5px] font-medium text-foreground hover:text-gold">
          ← 返回个人中心
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="成本看板"
        description={`统计窗口 ${metrics.from} 至 ${metrics.to}，数据来自 ai_metrics。`}
        actions={
          <Link href="/me" className="text-[13px] font-medium text-muted-foreground hover:text-foreground">
            ← 返回个人中心
          </Link>
        }
      />

      {metrics.alerts.length > 0 ? (
        <section
          aria-labelledby="ops-alerts-title"
          className="rounded-xl border border-destructive/30 bg-destructive/5 p-5"
        >
          <h2 id="ops-alerts-title" className="text-[14px] font-semibold text-destructive">
            预算告警（{metrics.alerts.length}）
          </h2>
          <ul className="mt-2 space-y-1 text-[13.5px] text-foreground">
            {metrics.alerts.map((alert) => (
              <li key={`${alert.code}-${alert.day}`}>· {formatAlert(alert)}</li>
            ))}
          </ul>
        </section>
      ) : (
        <p className="surface-card px-5 py-3.5 text-[13px] text-muted-foreground">
          当前窗口内无预算告警。预算：日 Token {formatNumber(metrics.budgets.dailyTokens)}、日对比{' '}
          {formatNumber(metrics.budgets.dailyCompares)} 次、P95（对话 / 匹配 / 对比）{' '}
          {formatLatency(metrics.budgets.p95ChatMs)} / {formatLatency(metrics.budgets.p95MatchMs)} /{' '}
          {formatLatency(metrics.budgets.p95CompareMs)}。
        </p>
      )}

      <dl className="grid grid-cols-2 gap-3.5 sm:grid-cols-4">
        <div className="surface-card px-5 py-4">
          <dt className="text-[12.5px] text-ink-3">请求总数</dt>
          <dd className="mt-1 font-serif text-[26px] font-semibold tabular-nums">
            {formatNumber(metrics.totals.requests)}
          </dd>
        </div>
        <div className="surface-card px-5 py-4">
          <dt className="text-[12.5px] text-ink-3">对比次数</dt>
          <dd className="mt-1 font-serif text-[26px] font-semibold tabular-nums">
            {formatNumber(metrics.totals.compareCount)}
          </dd>
        </div>
        <div className="surface-card px-5 py-4">
          <dt className="text-[12.5px] text-ink-3">Token 总量</dt>
          <dd className="mt-1 font-serif text-[26px] font-semibold tabular-nums">
            {formatNumber(metrics.totals.tokensIn + metrics.totals.tokensOut)}
          </dd>
        </div>
        <div className="surface-card px-5 py-4">
          <dt className="text-[12.5px] text-ink-3">P95 延迟（全部）</dt>
          <dd className="mt-1 font-serif text-[26px] font-semibold tabular-nums">
            {formatLatency(metrics.totals.p95Ms)}
          </dd>
        </div>
      </dl>

      <section aria-labelledby="ops-daily-title" className="flex flex-col gap-3">
        <h2 id="ops-daily-title" className="font-serif text-[20px] font-semibold">
          按天明细
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[880px] border-collapse text-left">
            <caption className="sr-only">最近 7 天的 AI 请求、token、P95 延迟与错误数</caption>
            <thead>
              <tr className="border-b border-hairline-strong text-[12px] font-medium text-ink-3">
                <th scope="col" className="py-2.5 pl-1 pr-4 font-medium">日期</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">请求</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">对话</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">匹配</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">对比</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">Token</th>
                <th scope="col" className="px-3 py-2.5 text-right font-medium">P95（对话/匹配/对比）</th>
                <th scope="col" className="px-3 py-2.5 pr-1 text-right font-medium">错误</th>
              </tr>
            </thead>
            <tbody>
              {metrics.days.map((row) => (
                <DayRow key={row.day} row={row} />
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-[12px] text-ink-3">
          P95 取请求级延迟的最近秩；断流请求记入 cancelled，不重复计费。
        </p>
      </section>
    </div>
  );
}
