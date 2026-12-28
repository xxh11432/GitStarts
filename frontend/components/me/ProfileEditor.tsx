'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { X } from 'lucide-react';

import { Label } from '@/components/ui/label';
import { saveProfile } from '@/lib/me';
import type { Profile } from '@/lib/types';

function TagField({
  id,
  label,
  placeholder,
  values,
  onChange,
}: {
  id: string;
  label: string;
  placeholder: string;
  values: string[];
  onChange: (values: string[]) => void;
}) {
  const [draft, setDraft] = useState('');

  const commit = () => {
    const additions = draft
      .split(/[,，]/)
      .map((item) => item.trim())
      .filter(Boolean);
    if (additions.length > 0) {
      const merged = Array.from(new Set([...values, ...additions])).slice(0, 20);
      onChange(merged);
    }
    setDraft('');
  };

  const remove = (value: string) => {
    onChange(values.filter((item) => item !== value));
  };

  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-[12.5px] font-medium text-ink-3">
        {label}
      </Label>
      <div className="flex min-h-[42px] flex-wrap items-center gap-1.5 rounded-lg border border-hairline bg-background px-2.5 py-1.5 focus-within:border-foreground">
        {values.map((value) => (
          <span
            key={value}
            className="inline-flex items-center gap-1 rounded-full bg-secondary px-2.5 py-0.5 text-[12px] text-foreground"
          >
            {value}
            <button
              type="button"
              onClick={() => remove(value)}
              aria-label={`移除 ${value}`}
              className="text-ink-3 hover:text-destructive"
            >
              <X className="size-3" aria-hidden />
            </button>
          </span>
        ))}
        <input
          id={id}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ',' || event.key === '，') {
              event.preventDefault();
              commit();
            } else if (event.key === 'Backspace' && !draft && values.length > 0) {
              onChange(values.slice(0, -1));
            }
          }}
          onBlur={commit}
          placeholder={placeholder}
          aria-label={label}
          className="min-w-[100px] flex-1 bg-transparent px-1 py-0.5 text-[13px] text-foreground outline-none placeholder:text-ink-3"
        />
      </div>
    </div>
  );
}

export default function ProfileEditor({ initial }: { initial: Profile }) {
  const router = useRouter();
  const [skills, setSkills] = useState(initial.skills);
  const [interests, setInterests] = useState(initial.interests);
  const [preferences, setPreferences] = useState(initial.preferences);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const submit = async () => {
    setBusy(true);
    setMessage('');
    setError('');
    try {
      await saveProfile({ skills, interests, preferences });
      setMessage('画像已保存，推荐位已刷新');
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存失败');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-3">
          <h2 className="font-serif text-[20px] font-semibold text-foreground">技术画像偏好</h2>
          <span className="text-[12.5px] text-ink-3">仅自己可见；输入后按回车或逗号添加</span>
        </div>
        <button
          type="button"
          onClick={submit}
          disabled={busy}
          className="btn-obsidian inline-flex h-[32px] items-center rounded-full px-4 text-[12.5px] font-medium disabled:opacity-45"
        >
          {busy ? '保存中…' : '保存画像'}
        </button>
      </div>

      <div className="surface-card grid gap-4 p-5 md:grid-cols-3">
        <TagField
          id="profile-skills"
          label="常用技术栈"
          placeholder="如 Java、TypeScript"
          values={skills}
          onChange={setSkills}
        />
        <TagField
          id="profile-interests"
          label="关注方向"
          placeholder="如 RAG 检索、Agent"
          values={interests}
          onChange={setInterests}
        />
        <TagField
          id="profile-preferences"
          label="选型偏好"
          placeholder="如 中文文档、轻量部署"
          values={preferences}
          onChange={setPreferences}
        />
      </div>
      {message ? <p className="text-[12.5px] text-success">{message}</p> : null}
      {error ? <p className="text-[12.5px] text-destructive">{error}</p> : null}
    </section>
  );
}
