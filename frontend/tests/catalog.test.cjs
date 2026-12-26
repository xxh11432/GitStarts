const { test } = require('node:test');
const assert = require('node:assert/strict');
const { renderToStaticMarkup } = require('react-dom/server');
const { createElement } = require('react');
const load = require('./load-ts');

const labels = load('lib/labels');
const { readmeUrl } = load('lib/readme-url');

test('README link always lands on GitHub and rejects traversal before URL normalization', () => {
  const root = 'https://github.com/example/project';
  const file = root + '/blob/main/README.md';
  assert.equal(readmeUrl('example/project', file), file);
  for (const source of [undefined, '', root, 'javascript:alert(1)', 'https://github.com.evil/a/b',
    'https://user@github.com/example/project/a', root + '/%2E./a', root + '/foo/../a',
    root + '/%252e%252e/a', root + '/foo%2f..', root + '/..\\a', 'https://github.com/another/repo']) {
    assert.equal(readmeUrl('example/project', source), root + '#readme');
  }
  assert.equal(readmeUrl('example/project', root + '/'), root + '/#readme');
});

test('frontier supports both rankings and all four observation sorts', async (t) => {
  assert.equal(labels.POOL_LABELS.frontier, '前沿高星');
  for (const sort of ['stars', 'starDelta7d', 'starDelta30d', 'velocity']) {
    const filters = readRepoFilters({ pool: 'frontier', sort, track: 'agent' }, true);
    assert.equal(repoQuery(filters), '?pool=frontier&sort=' + sort);
  }
  t.mock.method(globalThis, 'fetch', async (url) => Response.json(Object.fromEntries(
    new URL(url, 'https://example.invalid').searchParams,
  )));
  for (const type of ['frontier', 'frontier_growth']) {
    assert.deepEqual(await fetchRank(type), { type, limit: '100' });
  }
});

test('overview accepts an optional frontier list and rejects invalid values', async (t) => {
  const body = { catalogVersion: 2, deltaMode: 'pending', learnAgent: [], learnBackend: [], learnFullstack: [],
    hotSkills: [], trendingWeekly: [], trendingMonthly: [], frontier: [{ deltaSource: 'pending' }] };
  t.mock.method(globalThis, 'fetch', async () => Response.json(body));
  assert.deepEqual((await fetchRankOverview()).frontier, body.frontier);
  body.frontier = {};
  assert.equal(await fetchRankOverview(), null);
});

test('repository descriptions prefer trimmed Chinese and show distinct originals only', () => {
  for (const [description, descriptionZh, main, original] of [
    ['  A CLI  ', '  命令行工具 ', '命令行工具', 'A CLI'],
    [' 原文 ', '原文', '原文', ''],
    [' English ', '  ', 'English', ''],
    ['English', undefined, 'English', ''],
    ['  ', ' 中文 ', '中文', ''],
    [undefined, undefined, '', ''],
  ]) {
    const repo = { description, descriptionZh };
    assert.equal(labels.repoDescription(repo), main);
    assert.equal(labels.originalDescription(repo), original);
  }
});
const { activeFilterCount, hasCatalog, readRepoFilters, repoQuery, reposHref } = load('lib/repo-query');
const { fetchRank, fetchRankOverview, fetchRepos } = load('lib/api');
const RepoBadges = load('components/repo-badges').default;
const badges = (repo, monthly) => renderToStaticMarkup(createElement(RepoBadges, { repo, monthly }));

test('catalog labels and badges leave legacy rows untouched', () => {
  assert.equal(labels.POOL_LABELS.learnable, '可学习项目');
  assert.equal(labels.TRACK_LABELS.fullstack, '全栈');
  assert.equal(labels.DELTA_SOURCE_LABELS.estimated, '估算');
  assert.equal(badges({}), '');
  const html = badges({ difficulty: 'beginner', deployMode: 'docker-compose', skillKind: 'mcp_server' });
  assert.match(html, /入门.*Docker Compose.*MCP/);
});

test('weekly and monthly deltas distinguish zero, missing, pending and estimated values', () => {
  const repo = { starDelta7d: 420, starDelta30d: -3, deltaSource: 'estimated' };
  assert.equal(labels.formatStarDelta(repo), '+420/周');
  assert.equal(labels.formatStarDelta(repo, true), '-3/月');
  assert.equal(labels.formatStarDelta({ starDelta7d: 0 }), '0/周');
  assert.equal(labels.formatStarDelta({ starDelta7d: null }), null);
  assert.equal(badges({ ...repo, deltaSource: 'pending' }), '');
  assert.match(badges(repo, true), /估算.*-3\/月/);
  assert.doesNotMatch(badges({ ...repo, deltaSource: 'snapshot' }), /估/);
  assert.match(labels.deltaNote([repo], 'pending', '2026-12-25'), /2026-12-25.*估算.*快照累计中/);
});

test('both hot windows label cold-start frontier estimates and preserve measured deltas', () => {
  const repo = { poolType: 'frontier', starDelta7d: 700, starDelta30d: 3000, deltaSource: 'estimated' };
  assert.match(badges(repo, false), /\+700\/周.*估/);
  assert.match(badges(repo, true), /\+3000\/月.*估/);
  assert.doesNotMatch(badges({ ...repo, deltaSource: 'snapshot' }, false), /估/);
});

test('legacy metadata suppresses V2 filters and preserves old sorts and search links', () => {
  assert.equal(hasCatalog({}), false);
  assert.equal(hasCatalog({ catalogVersion: 1, pools: [{}] }), false);
  assert.equal(hasCatalog({ catalogVersion: 2 }), true);
  assert.equal(hasCatalog({ tracks: [{}] }), true);
  assert.equal(repoQuery(readRepoFilters({ pool: 'skill', sort: 'velocity', q: 'C++' }, false)), '?q=C%2B%2B');
  assert.equal(readRepoFilters({ sort: 'pushedAt' }, false).sort, 'pushedAt');
  assert.equal(readRepoFilters({}, true).pool, 'learnable');
  assert.equal(readRepoFilters({ topic: 'mcp' }, true).pool, 'all');
  assert.equal(activeFilterCount(readRepoFilters({}, true)), 0);
});

test('filters survive pagination, view switches and API serialization including false and zero', async (t) => {
  const raw = {
    q: 'C# & Go', pool: 'learnable', track: 'backend', difficulty: 'advanced', deployMode: 'local-dev',
    hasDockerCompose: 'false', minLearnScore: '0', minStars: '80', maxStars: '30000', sort: 'starDelta30d',
  };
  const filters = readRepoFilters(raw, true);
  assert.equal(filters.hasDockerCompose, false);
  assert.equal(filters.minLearnScore, 0);
  const href = reposHref({ ...filters, view: 'list' }, 3);
  const params = new URL(href, 'https://example.invalid').searchParams;
  assert.deepEqual(Object.fromEntries(params), { ...raw, view: 'list', page: '3' });
  t.mock.method(globalThis, 'fetch', async (url) => {
    assert.deepEqual(Object.fromEntries(new URL(url, 'https://example.invalid').searchParams), raw);
    return Response.json({ items: [] });
  });
  await fetchRepos(filters);
});

test('skill kind is scoped to skill and invalid parameters are discarded', () => {
  assert.equal(readRepoFilters({ pool: 'skill', skillKind: 'skill_pack' }, true).skillKind, 'skill_pack');
  assert.equal(readRepoFilters({ skillKind: 'mcp_server' }, true).pool, 'skill');
  const invalid = {
    pool: 'learnable', track: ['agent'], skillKind: 'skill_pack', sort: 'constructor', difficulty: 'unknown',
    hasDockerCompose: 'yes', minLearnScore: '101', minStars: '-1', maxStars: '1e6',
  };
  assert.equal(repoQuery(readRepoFilters(invalid, true)), '?pool=learnable');
});

test('overview fails closed on old routes, network errors and malformed responses', async (t) => {
  const mock = t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 404 }));
  assert.equal(await fetchRankOverview(), null);
  mock.mock.mockImplementation(async () => { throw Error('offline'); });
  assert.equal(await fetchRankOverview(), null);
  mock.mock.mockImplementation(async () => Response.json({ fullName: 'rank/overview' }));
  assert.equal(await fetchRankOverview(), null);
});

test('overview uses the aggregate source only for rows missing their own source', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url) => {
    assert.match(url, /\/api\/repos\/rank\/overview$/);
    return Response.json({
      catalogVersion: 2, deltaMode: 'estimated', learnAgent: [], learnBackend: [], learnFullstack: [],
      hotSkills: [], trendingWeekly: [{ starDelta7d: 10 }, { deltaSource: 'pending' }], trendingMonthly: [],
    });
  });
  const overview = await fetchRankOverview();
  assert.deepEqual(overview.trendingWeekly.map((repo) => repo.deltaSource), ['estimated', 'pending']);
});

test('rank defaults use the requested windows and preserve language and topic', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url) => Response.json(Object.fromEntries(
    new URL(url, 'https://example.invalid').searchParams,
  )));
  for (const type of ['learn_agent', 'learn_backend', 'learn_fullstack', 'skill_hot', 'trending_weekly', 'trending_monthly']) {
    const result = await fetchRank(type, 'C++', undefined, 'cli');
    assert.deepEqual(result, { type, language: 'C++', topic: 'cli', limit: type === 'trending_weekly' ? '20' : '30' });
  }
});
