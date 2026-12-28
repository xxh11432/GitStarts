'use client';

import { useEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';

const STORAGE_KEY = 'gitstars-theme';

/** 顶部主题切换：浅色（画廊暖纸面）与深色（哑光曜石黑），同步 meta theme-color。 */
export default function ThemeToggle() {
  const [isDark, setIsDark] = useState(false);

  useEffect(() => {
    setIsDark(document.documentElement.classList.contains('dark'));
  }, []);

  function toggle() {
    const next = !isDark;
    document.documentElement.classList.toggle('dark', next);
    const meta = document.getElementById('meta-theme-color');
    if (meta) {
      meta.setAttribute('content', next ? '#0B0C0E' : '#F7F6F2');
    }
    try {
      localStorage.setItem(STORAGE_KEY, next ? 'dark' : 'light');
    } catch {
      // 隐私模式下 localStorage 不可用时仅切换当前页面
    }
    setIsDark(next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={isDark ? '切换到浅色主题' : '切换到深色主题'}
      aria-pressed={isDark}
      title={isDark ? '切换到浅色主题' : '切换到深色主题'}
      className="inline-flex size-8 items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
    >
      {isDark ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
    </button>
  );
}
