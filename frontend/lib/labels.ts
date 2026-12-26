import type { Repo } from './types';

export function repoDescription(repo: Pick<Repo, 'description' | 'descriptionZh'>): string {
  return repo.descriptionZh?.trim() || repo.description?.trim() || '';
}

export function originalDescription(repo: Pick<Repo, 'description' | 'descriptionZh'>): string {
  const original = repo.description?.trim() || '';
  return original !== repoDescription(repo) ? original : '';
}

export const POOL_LABELS = { learnable: '可学习项目', skill: 'Skill 与 MCP', trending: '热榜风向标', frontier: '前沿高星' };
export const TRACK_LABELS = { agent: 'Agent', backend: '后端', fullstack: '全栈' };
export const SKILL_KIND_LABELS = {
  skill_pack: '技能包', single_skill: '单技能', mcp_server: 'MCP', coding_harness: '工作流',
};
export const DIFFICULTY_LABELS = { beginner: '入门', intermediate: '进阶', advanced: '深入' };
export const DEPLOY_MODE_LABELS = {
  'docker-compose': 'Docker Compose', docker: 'Docker', 'local-dev': '本地运行',
  'local-cli': '本地命令行', hybrid: '混合部署',
};
export const DELTA_SOURCE_LABELS = {
  snapshot: '每日快照', estimated: '估算', pending: '快照累计中',
};

export function formatStarDelta(repo: Repo, monthly = false): string | null {
  const value = monthly ? repo.starDelta30d : repo.starDelta7d;
  if (repo.deltaSource === 'pending' || value == null || !Number.isFinite(value)) return null;
  return `${value > 0 ? '+' : ''}${value}/${monthly ? '月' : '周'}`;
}

export function deltaNote(items: Repo[], mode?: Repo['deltaSource'], date?: string): string {
  const sources = new Set([mode, ...items.map((repo) => repo.deltaSource)]);
  return [
    date && `快照日期 ${date}`,
    sources.has('snapshot') && '按每日快照计算 Star 净增量',
    sources.has('estimated') && '标有「估」的增量按仓龄估算，使用日均 Star 乘以对应天数',
    sources.has('pending') && '快照累计中，数据不足的项目暂不显示增量',
  ].filter(Boolean).join(' · ');
}

export const PLATFORM_LABELS: Record<string, string> = {
  windows: 'Windows',
  mac: 'macOS',
  linux: 'Linux',
  android: 'Android',
  ios: 'iOS',
  harmony: 'HarmonyOS',
  extension: '浏览器扩展',
  other: '其他',
};

export function platformLabel(value?: string): string | undefined {
  if (!value) {
    return undefined;
  }
  return PLATFORM_LABELS[value] ?? value;
}

/** 语言色点：参考 GitHub linguist 的常用配色。 */
const LANGUAGE_COLORS: Record<string, string> = {
  typescript: '#3178c6',
  javascript: '#f1e05a',
  python: '#3572a5',
  go: '#00add8',
  rust: '#dea584',
  java: '#b07219',
  'c++': '#f34b7d',
  c: '#555555',
  'c#': '#178600',
  php: '#4f5d95',
  ruby: '#701516',
  swift: '#f05138',
  kotlin: '#a97bff',
  shell: '#89e051',
  html: '#e34c26',
  css: '#563d7c',
  vue: '#41b883',
  svelte: '#ff3e00',
  dart: '#00b4ab',
  elixir: '#6e4a7e',
  haskell: '#5e5086',
  lua: '#000080',
  scala: '#c22d40',
  'jupyter notebook': '#da5b0b',
  'objective-c': '#438eff',
};

const FALLBACK_LANGUAGE_COLOR = '#8b949e';

export function languageColor(value?: string): string {
  if (!value) {
    return FALLBACK_LANGUAGE_COLOR;
  }
  return LANGUAGE_COLORS[value.trim().toLowerCase()] ?? FALLBACK_LANGUAGE_COLOR;
}
