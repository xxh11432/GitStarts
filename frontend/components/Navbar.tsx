import Link from 'next/link';

import BasketPill from './compare/BasketPill';
import CommandMenu from './command-menu';
import LoginButton from './LoginButton';
import MobileNav from './mobile-nav';
import NavLinks from './nav-links';
import ThemeToggle from './theme-toggle';
import UserMenu from './UserMenu';
import { fetchMe } from '@/lib/api';

export default async function Navbar() {
  const me = await fetchMe();
  const nickname = me?.nickname ?? 'GitHub 用户';

  return (
    <header className="topbar-glass sticky top-0 z-40 h-[60px]">
      <div className="mx-auto grid h-full max-w-container grid-cols-[1fr_auto_1fr] items-center gap-1 px-4 sm:gap-4 sm:px-7">
        <Link
          href="/"
          className="inline-flex w-fit shrink-0 items-center gap-2.5 text-[15px] font-semibold tracking-[-0.03em] text-foreground"
          aria-label="GitStars 首页"
        >
          <img
            src="/icon.svg"
            alt=""
            width={24}
            height={24}
            className="size-6 shrink-0 rounded-[6px] shadow-sm"
          />
          <span translate="no">GitStars</span>
        </Link>

        <nav className="hidden items-center justify-center md:flex" aria-label="主导航">
          <NavLinks />
        </nav>

        <div className="col-start-3 flex items-center justify-end gap-1.5 sm:gap-2">
          <CommandMenu />
          <BasketPill />
          <ThemeToggle />
          {me ? (
            <UserMenu nickname={nickname} avatarUrl={me.avatarUrl} />
          ) : (
            <LoginButton next="/" compact />
          )}
          <MobileNav
            authenticated={Boolean(me)}
            nickname={nickname}
            avatarUrl={me?.avatarUrl}
          />
        </div>
      </div>
    </header>
  );
}
