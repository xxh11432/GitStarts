import { loginHref } from '@/lib/client';
import GithubMark from '@/components/github-mark';
import { cn } from '@/lib/utils';

export default function LoginButton({
  next,
  compact = false,
  className,
}: {
  next?: string;
  compact?: boolean;
  className?: string;
}) {
  return (
    <a
      href={loginHref(next)}
      className={cn(
        'inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-full font-medium transition-all',
        compact
          ? 'btn-obsidian h-8 px-3.5 text-[12.5px]'
          : 'btn-obsidian h-10 px-5 text-[14px]',
        className,
      )}
    >
      <GithubMark className={compact ? 'size-3.5' : 'size-4'} />
      {compact ? '登录' : '使用 GitHub 登录'}
    </a>
  );
}
