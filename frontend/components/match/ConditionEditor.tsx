'use client';

import { useId } from 'react';
import { Plus, Trash2 } from 'lucide-react';

import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import type { MatchCondition, Requirement } from '@match';

const KEY_OPTIONS: { value: string; label: string; hint: string }[] = [
  { value: 'platform', label: '平台', hint: 'windows / macos / linux / android / ios / harmony' },
  { value: 'language', label: '语言', hint: 'TypeScript / Python / Go' },
  { value: 'license', label: '许可证', hint: 'MIT / Apache-2.0 / GPL-3.0' },
  { value: 'category', label: '类目', hint: '站内类目名称' },
  { value: 'min_stars', label: '最低 Star', hint: '例如 1000' },
  { value: 'active_within_days', label: '最近活跃', hint: '最近 N 天内有提交' },
  { value: 'self_hosted', label: '自托管', hint: 'true / docker' },
  { value: 'chinese_fulltext', label: '中文全文检索', hint: 'true' },
  { value: 'open_source', label: '开源', hint: 'true' },
];

export function conditionLabel({ key, value }: MatchCondition) {
  const title = KEY_OPTIONS.find((option) => option.value === key)?.label ?? key;
  if (String(value) === 'true') return title;
  if (String(value) === 'false') return `${title} · 否`;
  const text = Array.isArray(value) ? value.join(' / ') : String(value);
  return `${title} · ${text === 'docker' ? 'Docker' : text}`;
}

function asInputValue(value: MatchCondition['value']): string {
  return Array.isArray(value) ? value.join(', ') : String(value);
}

function updateCondition(
  conditions: MatchCondition[],
  index: number,
  patch: Partial<MatchCondition>,
): MatchCondition[] {
  return conditions.map((condition, current) =>
    current === index ? { ...condition, ...patch } : condition,
  );
}

interface Props {
  requirement: Requirement;
  onChange: (requirement: Requirement) => void;
  onApply: () => void;
  disabled?: boolean;
  example?: boolean;
}

export default function ConditionEditor({ requirement, onChange, onApply, disabled, example = false }: Props) {
  const id = useId();
  const setConditions = (field: 'must' | 'should', conditions: MatchCondition[]) => {
    onChange({ ...requirement, [field]: conditions });
  };

  const renderConditions = (field: 'must' | 'should', title: string, hint: string) => (
    <section className="flex flex-col gap-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-[13.5px] font-semibold text-foreground">{title}</h3>
          <p className="mt-0.5 text-[12px] text-ink-3">{hint}</p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || requirement[field].length >= 10}
          onClick={() => setConditions(field, [...requirement[field], { key: 'platform', value: '' }])}
          className="h-8 rounded-lg border-hairline bg-card text-[12.5px]"
        >
          <Plus className="size-3.5" aria-hidden />
          添加
        </Button>
      </div>

      {requirement[field].length === 0 ? (
        <p className="rounded-lg border border-dashed border-hairline-strong px-3 py-3 text-[12px] text-ink-3">
          暂无{title}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {requirement[field].map((condition, index) => {
            const known = KEY_OPTIONS.some((option) => option.value === condition.key);
            return (
              <li
                key={`${field}-${index}`}
                className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 sm:grid-cols-[124px_minmax(0,1fr)_auto]"
              >
                <Select
                  value={condition.key}
                  disabled={disabled}
                  onValueChange={(value) =>
                    setConditions(
                      field,
                      updateCondition(requirement[field], index, { key: value }),
                    )
                  }
                >
                  <SelectTrigger
                    aria-label={`${title} ${index + 1}`}
                    className="col-span-full h-9 rounded-lg border-hairline bg-card text-[12.5px] sm:col-auto"
                  >
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {!known ? <SelectItem value={condition.key}>{condition.key}</SelectItem> : null}
                    {KEY_OPTIONS.map((option) => (
                      <SelectItem key={option.value} value={option.value}>
                        {option.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Input
                  aria-label={`${title} ${index + 1} 的值`}
                  value={asInputValue(condition.value)}
                  disabled={disabled}
                  onChange={(event) =>
                    setConditions(
                      field,
                      updateCondition(requirement[field], index, { value: event.target.value }),
                    )
                  }
                  placeholder={KEY_OPTIONS.find((option) => option.value === condition.key)?.hint}
                  className="h-9 rounded-lg border-hairline bg-card font-mono text-[12px]"
                />
                <button
                  type="button"
                  aria-label={`删除${title} ${index + 1}`}
                  disabled={disabled}
                  onClick={() =>
                    setConditions(
                      field,
                      requirement[field].filter((_, current) => current !== index),
                    )
                  }
                  className="inline-flex size-8 items-center justify-center rounded-lg text-ink-3 transition-colors hover:bg-secondary hover:text-destructive disabled:opacity-40"
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </button>
                {example && (
                  <div className="col-span-full flex flex-wrap items-center gap-3 pb-1 text-[12px] text-muted-foreground">
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={condition.enabled !== false}
                        disabled={disabled}
                        onChange={(event) => setConditions(field, updateCondition(requirement[field], index, {
                          enabled: event.target.checked,
                        }))}
                      />
                      启用
                    </label>
                    <label className="inline-flex items-center gap-1">
                      <input
                        type="checkbox"
                        checked={field === 'must'}
                        disabled={disabled || requirement[field === 'must' ? 'should' : 'must'].length >= 10}
                        onChange={() => {
                          const other = field === 'must' ? 'should' : 'must';
                          onChange({
                            ...requirement,
                            [field]: requirement[field].filter((_, i) => i !== index),
                            [other]: [...requirement[other], condition],
                          });
                        }}
                      />
                      必需
                    </label>
                    <label className="inline-flex items-center gap-1">
                      权重 {condition.weight ?? 1}
                      <input
                        type="range" min={1} max={5} step={1}
                        className="w-20 accent-foreground"
                        value={condition.weight ?? 1}
                        disabled={disabled || condition.enabled === false}
                        onChange={(event) => setConditions(field, updateCondition(requirement[field], index, {
                          weight: Number(event.target.value),
                        }))}
                      />
                    </label>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );

  return (
    <section className="surface-card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-3.5">
        <div>
          <h2 className="text-[14px] font-semibold text-foreground">编辑结构化条件</h2>
          <p className="mt-0.5 text-[12px] text-ink-3">
            {example
              ? '本地示例仅演示条件重排。必需项权重加倍，未满足会扣分，无法确认不计分。'
              : '修正或补充条件后，点击「应用条件重排」重新检索。'}
          </p>
        </div>
        <button
          type="button"
          onClick={onApply}
          disabled={disabled}
          className="btn-obsidian inline-flex h-8 items-center rounded-full px-4 text-[12.5px] font-medium disabled:opacity-45"
        >
          应用条件重排
        </button>
      </div>

      <div className="flex flex-col gap-5 p-5">
        {requirement.degraded ? (
          <Alert className="rounded-lg border-hairline bg-secondary text-foreground">
            <AlertDescription className="text-[12.5px] text-muted-foreground">
              模型未能稳定抽取条件，以下内容按原文直接检索生成，请人工核对后再使用。
            </AlertDescription>
          </Alert>
        ) : null}

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-goal`} className="text-[13px] font-medium text-foreground">
            目标摘要
          </Label>
          <Input
            id={`${id}-goal`}
            value={requirement.goal}
            maxLength={500}
            readOnly={example}
            disabled={disabled}
            onChange={(event) => onChange({ ...requirement, goal: event.target.value })}
            className="h-9 rounded-lg border-hairline bg-card text-[13px]"
          />
        </div>

        <div className="grid gap-6 xl:grid-cols-2">
          {renderConditions('must', '硬条件', '不满足会被扣掉条件覆盖分')}
          {renderConditions('should', '软偏好', '用于重排加分，不作硬性过滤')}
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={`${id}-exclude`} className="text-[13px] font-medium text-foreground">
            排除关键词
          </Label>
          <Input
            id={`${id}-exclude`}
            defaultValue={requirement.exclude.join(', ')}
            disabled={disabled}
            onChange={(event) =>
              onChange({
                ...requirement,
                exclude: event.target.value
                  .split(/[,，]/)
                  .map((item) => item.trim())
                  .filter(Boolean)
                  .slice(0, 10),
              })
            }
            placeholder="多个关键词用逗号分隔"
            className="h-9 rounded-lg border-hairline bg-card text-[13px]"
          />
        </div>
      </div>
    </section>
  );
}
