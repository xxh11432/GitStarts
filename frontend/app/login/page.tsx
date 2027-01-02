import Link from 'next/link';
import { redirect } from 'next/navigation';

import LoginButton from '@/components/LoginButton';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { fetchMe } from '@/lib/api';
import { safeNext } from '@/lib/client';

export const dynamic = 'force-dynamic';

interface PageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

export default async function LoginPage({ searchParams }: PageProps) {
  const [sp, me] = await Promise.all([searchParams, fetchMe()]);
  const rawNext = sp.next;
  const next = safeNext(typeof rawNext === 'string' ? rawNext : undefined);
  const failed = sp.error === 'oauth';

  if (me) {
    redirect(next);
  }

  return (
    <div className="mx-auto flex max-w-[420px] flex-col gap-5 pt-10 sm:pt-20">
      <section className="surface-card flex flex-col gap-5 p-7">
        <div className="flex items-center gap-2.5">
          <img src="/icon.svg" alt="" width={28} height={28} className="size-7 rounded-[7px]" />
          <span translate="no" className="text-[15px] font-semibold tracking-[-0.02em]">
            GitStars
          </span>
        </div>

        <div>
          <h1 className="font-serif text-[28px] font-semibold leading-[1.2] text-foreground">
            登录 GitStars
          </h1>
          <p className="mt-2.5 text-[14px] leading-relaxed text-muted-foreground">
            未登录时可浏览仓库、榜单并体验示例。登录后即可使用实时 AI 对话与深度对比，每日提供固定额度。
          </p>
        </div>

        {failed ? (
          <Alert variant="destructive" className="rounded-xl border-destructive/30 bg-destructive/5 px-3.5 py-2.5">
            <AlertDescription className="text-[13px]">GitHub 登录未完成，请重试。</AlertDescription>
          </Alert>
        ) : null}

        <LoginButton next={next} className="w-full" />

        <p className="rounded-lg bg-secondary px-3.5 py-2.5 text-[12px] leading-relaxed text-muted-foreground">
          仅使用 GitHub 公开资料（昵称、头像、公开邮箱）创建账号，不存储密码，也不会读写你的仓库。
        </p>
      </section>

      <Link
        href="/"
        className="text-center text-[13px] text-muted-foreground transition-colors hover:text-foreground"
      >
        ← 返回首页
      </Link>
    </div>
  );
}
