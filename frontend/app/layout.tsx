import type { Metadata } from 'next';
import '@fontsource/ibm-plex-mono/latin-400.css';
import '@fontsource/ibm-plex-mono/latin-500.css';
import './globals.css';
import { TooltipProvider } from '@/components/ui/tooltip';
import { Toaster } from '@/components/ui/sonner';
import AppShell from '@/components/app-shell';
import Navbar from '@/components/Navbar';

export const metadata: Metadata = {
  title: 'GitStars — 找到能直接跑起来的开源项目',
  description: '按真实场景语义召回候选，对照 README 与配置文件证据完成 8 维横向选型。',
};

const THEME_INIT_SCRIPT =
  "(function(){try{var raw=localStorage.getItem('gitstars-theme');var dark=raw==='dark'||(!raw&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);if(dark){document.documentElement.classList.add('dark');var m=document.getElementById('meta-theme-color');if(m)m.setAttribute('content','#0B0C0E');}}catch(e){}})();";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" className="font-sans" suppressHydrationWarning>
      <head>
        <meta name="theme-color" content="#F7F6F2" id="meta-theme-color" />
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="flex min-h-dvh flex-col bg-background text-foreground">
        <TooltipProvider delayDuration={200}>
          <a
            href="#main-content"
            className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3.5 focus:z-50 focus:rounded-lg focus:bg-card focus:px-4 focus:py-2 focus:text-[13px] focus:text-foreground focus:shadow-float"
          >
            跳到主要内容
          </a>
          <Navbar />
          <AppShell>{children}</AppShell>
          <Toaster />
        </TooltipProvider>
      </body>
    </html>
  );
}
