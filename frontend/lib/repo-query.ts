import { DEPLOY_MODE_LABELS, DIFFICULTY_LABELS, POOL_LABELS, SKILL_KIND_LABELS, TRACK_LABELS } from './labels';
import type { MetaResponse, Repo } from './types';

export const SORTS = {
  stars: 'Stars 最多', active: '活跃度优先', pushedAt: '最近更新', created: '最新创建', forks: 'Fork 最多',
};
export const CATALOG_SORTS = {
  learnScore: '可学习度', starDelta7d: '周增速', starDelta30d: '月增速', velocity: '综合增速',
};
export const POOLS = { all: '全部项目', ...POOL_LABELS };

export interface ListParams {
  q?: string;
  category?: string;
  language?: string;
  topic?: string;
  platform?: string;
  license?: string;
  pool?: Repo['poolType'] | 'all';
  track?: Repo['track'];
  difficulty?: Repo['difficulty'];
  deployMode?: Repo['deployMode'];
  skillKind?: Repo['skillKind'];
  hasDockerCompose?: boolean;
  minLearnScore?: number;
  minStars?: number;
  maxStars?: number;
  sort?: keyof typeof SORTS | keyof typeof CATALOG_SORTS;
  order?: string;
  page?: number;
  size?: number;
}

export type RepoFilters = Omit<ListParams, 'page' | 'size'> & { view?: string };

export function hasCatalog(meta: MetaResponse): boolean {
  if (meta.catalogVersion != null) return meta.catalogVersion >= 2;
  return [meta.pools, meta.tracks, meta.difficulties, meta.deployModes, meta.skillKinds]
    .some((facets) => facets?.length);
}

export function option<T extends string>(labels: Record<T, string>, raw?: string): T | undefined {
  return raw && Object.hasOwn(labels, raw) ? raw as T : undefined;
}

export function readRepoFilters(
  params: Record<string, string | string[] | undefined>,
  catalog: boolean,
): ListParams {
  const value = (key: string) => typeof params[key] === 'string' ? params[key] || undefined : undefined;
  function integer(key: string, min: number, max = Number.MAX_SAFE_INTEGER) {
    const raw = value(key);
    const n = Number(raw);
    return raw && /^\d+$/.test(raw) && n >= min && n <= max ? n : undefined;
  }
  const base = {
    q: value('q'), category: value('category'), language: value('language'),
    topic: value('topic'), platform: value('platform'), license: value('license'),
  };
  const sort = option(SORTS, value('sort'));
  const order = value('order');
  if (!catalog) return { ...base, sort, order };

  // 从分类、主题等旧链接进入时，保留跨池搜索范围。
  const skillKind = option(SKILL_KIND_LABELS, value('skillKind'));
  const pool = option(POOLS, value('pool'))
    ?? (skillKind ? 'skill' : Object.values(base).some(Boolean) ? 'all' : 'learnable');
  const compose = value('hasDockerCompose');
  return {
    ...base, pool, order,
    sort: sort ?? option(CATALOG_SORTS, value('sort')),
    track: pool === 'frontier' ? undefined : option(TRACK_LABELS, value('track')),
    difficulty: option(DIFFICULTY_LABELS, value('difficulty')),
    deployMode: option(DEPLOY_MODE_LABELS, value('deployMode')),
    skillKind: pool === 'skill' ? skillKind : undefined,
    hasDockerCompose: compose === 'true' ? true : compose === 'false' ? false : undefined,
    minLearnScore: integer('minLearnScore', 0, 100),
    minStars: integer('minStars', 1),
    maxStars: integer('maxStars', 1),
  };
}

export function activeFilterCount(filters: RepoFilters): number {
  const { view, order, sort, pool, ...rest } = filters;
  return Number(pool != null && pool !== 'learnable')
    + Object.values(rest).filter((value) => value != null && value !== '').length;
}

export function repoQuery(params: ListParams & { view?: string }): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value != null && value !== '') qs.set(key, String(value));
  }
  const query = qs.toString();
  return query ? `?${query}` : '';
}

export function reposHref(filters: RepoFilters, page?: number): string {
  return `/repos${repoQuery({ ...filters, page })}`;
}
