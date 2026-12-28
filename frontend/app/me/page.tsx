import Link from 'next/link';
import { redirect } from 'next/navigation';

import AccountDangerZone from '@/components/me/AccountDangerZone';
import IdentityBindings from '@/components/me/IdentityBindings';
import ProfileEditor from '@/components/me/ProfileEditor';
import RecommendationList from '@/components/me/RecommendationList';
import QuotaBadge from '@/components/QuotaBadge';
import SectionHeading from '@/components/section-heading';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import {
  fetchMe,
  fetchMyComparisons,
  fetchMyConversations,
  fetchMyFavorites,
  fetchMyIdeas,
  fetchProfile,
  fetchRecommendations,
} from '@/lib/api';
import type { Profile } from '@/lib/types';

export const dynamic = 'force-dynamic';

const EMPTY_PROFILE: Profile = { skills: [], interests: [], preferences: [] };

function formatTime(value?: string): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—';
}

export default async function MePage() {
  const me = await fetchMe();
  if (!me) {
    redirect('/login?next=/me');
  }

  const [profile, recommendations, favorites, ideas, comparisons, conversations] = await Promise.all([
    fetchProfile(),
    fetchRecommendations(6),
    fetchMyFavorites(1, 5),
    fetchMyIdeas(1, 5),
    fetchMyComparisons(1, 5),
    fetchMyConversations(1, 5),
  ]);

  const nickname = me.nickname ?? 'GitHub 用户';
  const assets = [
    {
      title: '收藏仓库',
      count: favorites?.total ?? 0,
      href: '/me/favorites',
      description: '跨设备同步，支持备注',
    },
    {
      title: '对比记录',
      count: comparisons?.total ?? 0,
      href: '/me/comparisons',
      description: '支持导出与只读分享',
    },
    {
      title: '会话历史',
      count: conversations?.total ?? 0,
      href: '/me/conversations',
      description: '回看工具检索与仓库卡片',
    },
    {
      title: '保存的想法',
      count: ideas?.total ?? 0,
      href: '/me/ideas',
      description: '保留结构化条件继续选型',
    },
  ];

  // 仅向客户端组件传递视图必需字段
  const projectedProfile: Profile = profile
    ? {
        skills: profile.skills,
        interests: profile.interests,
        preferences: profile.preferences,
        updatedAt: profile.updatedAt,
      }
    : EMPTY_PROFILE;

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-wrap items-end justify-between gap-5 border-b border-hairline pb-6">
        <div className="flex items-center gap-4">
          <Avatar className="size-[50px] rounded-full border border-hairline">
            {me.avatarUrl ? <AvatarImage src={me.avatarUrl} alt="" /> : null}
            <AvatarFallback className="btn-obsidian text-[18px] font-medium">
              {nickname.slice(0, 1)}
            </AvatarFallback>
          </Avatar>
          <div className="min-w-0">
            <h1 className="truncate font-serif text-[26px] font-semibold leading-[1.2] text-foreground">
              {nickname}
            </h1>
            <p className="mt-1 text-[13px] text-ink-3">
              已绑定 GitHub 账号 · 每日 00:00 重置 AI 额度
            </p>
          </div>
        </div>
        <QuotaBadge initial={me.quota} variant="card" />
      </header>

      <section className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4" aria-label="我的资产">
        {assets.map((asset) => (
          <Link
            key={asset.title}
            href={asset.href}
            className="surface-card surface-card-hover flex flex-col gap-1.5 px-5 py-[18px] text-left"
          >
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-[13px] font-medium text-muted-foreground">{asset.title}</span>
              <span className="font-serif text-[26px] font-semibold tabular-nums text-foreground">
                {asset.count}
              </span>
            </div>
            <span className="text-[12px] text-ink-3">{asset.description}</span>
          </Link>
        ))}
      </section>

      <ProfileEditor initial={projectedProfile} />

      <section className="flex flex-col gap-4">
        <SectionHeading
          title="为你推荐"
          subtitle="按技能、兴趣与偏好匹配，已排除收藏过的仓库"
          count={recommendations?.length ?? 0}
        />
        <RecommendationList items={recommendations ?? []} />
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="surface-card flex min-w-0 flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-2 border-b border-hairline px-5 py-3.5">
            <h2 className="text-[14px] font-semibold text-foreground">最近对比</h2>
            <Link
              href="/me/comparisons"
              className="text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
            >
              全部 →
            </Link>
          </div>
          <div className="p-4">
            {comparisons?.items.length ? (
              <ul className="flex flex-col gap-2">
                {comparisons.items.map((item, index) => (
                  <li key={item.id}>
                    <Link
                      href={`/me/comparisons/${item.id}`}
                      className="flex min-w-0 items-start gap-3 rounded-lg bg-secondary/45 px-3.5 py-2.5 transition-colors hover:bg-secondary"
                    >
                      <span className="font-serif text-[14px] italic text-ink-3">
                        0{index + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-mono text-[12.5px] text-foreground">
                          {item.repoKeys.join(' vs ')}
                        </p>
                        <p className="mt-0.5 text-[11.5px] text-ink-3">
                          {formatTime(item.createdAt)} · {item.shared ? '已分享' : '仅自己可见'}
                        </p>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-1 py-2 text-[13px] text-ink-3">还没有对比记录。</p>
            )}
          </div>
        </section>

        <section className="surface-card flex min-w-0 flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-2 border-b border-hairline px-5 py-3.5">
            <h2 className="text-[14px] font-semibold text-foreground">最近会话</h2>
            <Link
              href="/me/conversations"
              className="text-[12.5px] font-medium text-muted-foreground transition-colors hover:text-gold"
            >
              全部 →
            </Link>
          </div>
          <div className="p-4">
            {conversations?.items.length ? (
              <ul className="flex flex-col gap-2">
                {conversations.items.map((item, index) => (
                  <li key={item.id}>
                    <Link
                      href={`/me/conversations/${item.id}`}
                      className="flex min-w-0 items-start gap-3 rounded-lg bg-secondary/45 px-3.5 py-2.5 transition-colors hover:bg-secondary"
                    >
                      <span className="font-serif text-[14px] italic text-ink-3">
                        0{index + 1}
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] text-foreground">
                          {item.title || `会话 #${item.id}`}
                        </p>
                        <p className="mt-0.5 text-[11.5px] text-ink-3">
                          {item.messageCount} 条消息 · {formatTime(item.updatedAt)}
                        </p>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-1 py-2 text-[13px] text-ink-3">还没有会话记录。</p>
            )}
          </div>
        </section>
      </div>

      <IdentityBindings />
      <AccountDangerZone />
    </div>
  );
}
