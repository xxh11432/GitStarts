import { cache } from 'react';
import { cookies } from 'next/headers';
import { repoQuery, type ListParams } from './repo-query';
import type { CompareResultView, ComparisonDetail, ComparisonSummary } from './compare';
import type {
  ConversationDetail,
  ConversationSummary,
  FavoriteStatus,
  FavoriteView,
  IdeaView,
  Me,
  MetaResponse,
  OpsMetrics,
  PageResult,
  Profile,
  RankOverview,
  ReadmeSummary,
  Recommendation,
  Repo,
  RepoHistory,
} from './types';

// 服务端渲染必须使用绝对地址；本地开发默认后端在 127.0.0.1:8080（Docker 内由 API_INTERNAL_URL 覆盖）
const INTERNAL = process.env.API_INTERNAL_URL
  || (process.env.NODE_ENV === 'development' ? 'http://127.0.0.1:8080' : '');
export const API_BASE = INTERNAL ? `${INTERNAL}/api` : '/api';

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok) {
    throw new Error(`请求失败：${res.status}`);
  }
  return res.json();
}

export type { ListParams } from './repo-query';

export async function fetchRepos(params: ListParams): Promise<PageResult<Repo>> {
  return getJson(`${API_BASE}/repos${repoQuery(params)}`);
}

export type RankType = 'total' | 'active' | 'weekly' | 'monthly' | 'new'
  | 'learn_agent' | 'learn_backend' | 'learn_fullstack' | 'skill_hot'
  | 'trending_weekly' | 'trending_monthly' | 'frontier' | 'frontier_growth';

export async function fetchRankOverview(): Promise<RankOverview | null> {
  try {
    // 旧服务可能将 rank/overview 当成 owner/name，不能仅检查 HTTP 状态。
    const data = await getJson<RankOverview>(`${API_BASE}/repos/rank/overview`);
    const lists = [data.learnAgent, data.learnBackend, data.learnFullstack,
      data.hotSkills, data.trendingWeekly, data.trendingMonthly];
    if (data.frontier != null) lists.push(data.frontier);
    if (!(data.catalogVersion >= 2) || !lists.every(Array.isArray)) return null;
    // 单仓来源优先。仅提供整体口径时，也要标明估算或隐藏未就绪的增量。
    for (const repos of lists) {
      for (const repo of repos) repo.deltaSource ??= data.deltaMode;
    }
    return data;
  } catch {
    return null;
  }
}

export async function fetchRank(
  type: RankType = 'total',
  language?: string,
  limit = type.startsWith('frontier') ? 100 : type.startsWith('learn_') || type === 'trending_monthly' || type === 'skill_hot' ? 30 : 20,
  topic?: string,
): Promise<Repo[]> {
  const qs = new URLSearchParams();
  qs.set('type', type);
  if (language) {
    qs.set('language', language);
  }
  if (topic) {
    qs.set('topic', topic);
  }
  qs.set('limit', String(limit));
  return getJson(`${API_BASE}/repos/rank?${qs.toString()}`);
}

export const fetchMeta = cache(async (): Promise<MetaResponse> => {
  return getJson(`${API_BASE}/meta`);
});

export async function fetchRepo(fullName: string): Promise<Repo> {
  return getJson(`${API_BASE}/repos/${fullName}`);
}

export async function fetchRepoSummary(fullName: string): Promise<ReadmeSummary> {
  return getJson(`${API_BASE}/repos/${fullName}/readme`);
}

export async function fetchRepoHistory(
  fullName: string,
  days: 7 | 30 | 90 = 30,
): Promise<RepoHistory | null> {
  try {
    const data = await getJson<RepoHistory>(`${API_BASE}/repos/${fullName}/history?days=${days}`);
    return Array.isArray(data?.points) ? data : null;
  } catch {
    return null;
  }
}

export async function fetchSimilarRepos(fullName: string, limit = 6): Promise<Repo[]> {
  return getJson(`${API_BASE}/repos/similar/${fullName}?limit=${limit}`);
}

/**
 * 服务端读取只读分享的对比：无需登录，且只返回这一条对比。
 */
export async function fetchSharedComparison(token: string): Promise<{
  repoKeys: string[];
  schemaVersion: string;
  result: CompareResultView;
  createdAt?: string;
}> {
  if (!/^[a-f0-9]{32}$/i.test(token)) {
    throw new Error('分享链接无效');
  }
  return getJson(`${API_BASE}/comparisons/share/${token}`);
}

/**
 * 服务端读取当前登录用户的个人数据：透传会话 Cookie。
 * 未登录/无权限返回 null；后端其他错误直接抛出，避免被误当成空数据。
 */
async function getAuthedJson<T>(path: string): Promise<T | null> {
  const cookieHeader = (await cookies()).toString();
  if (!cookieHeader) {
    return null;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { cookie: cookieHeader },
    cache: 'no-store',
  });
  if (res.status === 401 || res.status === 403 || res.status === 404) {
    return null;
  }
  if (!res.ok) {
    throw new Error(`请求失败：${res.status}`);
  }
  return (await res.json()) as T;
}

export async function fetchMyIdeas(page = 1, size = 20): Promise<PageResult<IdeaView> | null> {
  return getAuthedJson(`/ideas?page=${page}&size=${size}`);
}

export async function fetchIdea(id: string | number): Promise<IdeaView | null> {
  return getAuthedJson(`/ideas/${id}`);
}

export async function fetchMyComparisons(
  page = 1,
  size = 20,
  ideaId?: number,
): Promise<PageResult<ComparisonSummary> | null> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  if (ideaId) {
    params.set('ideaId', String(ideaId));
  }
  return getAuthedJson(`/comparisons?${params.toString()}`);
}

export async function fetchComparison(id: string | number): Promise<ComparisonDetail | null> {
  return getAuthedJson(`/comparisons/${id}`);
}

export async function fetchMyFavorites(page = 1, size = 20): Promise<PageResult<FavoriteView> | null> {
  return getAuthedJson(`/favorites?page=${page}&size=${size}`);
}

export async function fetchFavoriteStatus(fullName: string): Promise<FavoriteStatus | null> {
  return getAuthedJson(`/favorites/status?fullName=${encodeURIComponent(fullName)}`);
}

/** 列表页批量收藏状态：一次请求覆盖当前页所有仓库。 */
export async function fetchFavoriteStatuses(
  fullNames: string[],
): Promise<Record<string, FavoriteStatus> | null> {
  if (fullNames.length === 0) {
    return {};
  }
  return getAuthedJson(
    `/favorites/statuses?fullNames=${encodeURIComponent(fullNames.slice(0, 50).join(','))}`,
  );
}

export async function fetchProfile(): Promise<Profile | null> {
  return getAuthedJson('/profile');
}

export async function fetchRecommendations(limit = 6): Promise<Recommendation[] | null> {
  return getAuthedJson(`/profile/recommendations?limit=${limit}`);
}

/** 成本看板：仅 OPS_GITHUB_LOGINS 中的账号可读，无权限返回 null。 */
export async function fetchOpsMetrics(days = 7): Promise<OpsMetrics | null> {
  return getAuthedJson(`/ops/metrics?days=${days}`);
}

export async function fetchMyConversations(page = 1, size = 20): Promise<PageResult<ConversationSummary> | null> {
  return getAuthedJson(`/conversations?page=${page}&size=${size}`);
}

export async function fetchConversation(id: string | number): Promise<ConversationDetail | null> {
  return getAuthedJson(`/conversations/${id}`);
}

/**
 * 服务端读取当前登录用户：把浏览器会话 Cookie 透传给 backend。
 * 未登录或后端不可用时返回 null，页面按匿名处理。
 */
export const fetchMe = cache(async (): Promise<Me | null> => {
  const cookieHeader = (await cookies()).toString();
  if (!cookieHeader) {
    return null;
  }
  try {
    const res = await fetch(`${API_BASE}/auth/me`, {
      headers: { cookie: cookieHeader },
      cache: 'no-store',
    });
    if (!res.ok) {
      return null;
    }
    return (await res.json()) as Me;
  } catch {
    return null;
  }
});
