const { test } = require('node:test');
const assert = require('node:assert/strict');
const load = require('./load-ts');

const { exampleComparison, exampleRequirement, rankExamples } = load('lib/guest-showcase');
const { chatHistory, resolveMode, runMatch } = load('lib/turns');
const { comparisonMarkdown, streamCompare, shareComparison } = load('lib/compare');
const { streamChat } = load('lib/chat');
const { saveIdeaConditions, streamMatch } = load('lib/match');

test('explicit mode wins, auto distinguishes selection from follow-up', () => {
  assert.equal(resolveMode('match', '为什么？'), 'match');
  assert.equal(resolveMode('chat', '找一个开源替代'), 'chat');
  assert.equal(resolveMode('auto', '找一个开源替代'), 'match');
  assert.equal(resolveMode('auto', '它们的许可有什么差异？'), 'chat');
});

test('offline matching respects disabled, required, weighted and unknown conditions', () => {
  const rule = { key: 'language', value: 'TypeScript' };
  const goal = { ...exampleRequirement(), must: [], should: [rule, { key: 'license', value: 'MIT' }] };
  const first = () => rankExamples(goal)[0].repo.fullName;
  assert.equal(first(), 'labring/FastGPT');
  goal.should[1].weight = 5;
  assert.equal(first(), 'Mintplex-Labs/anything-llm');
  goal.should[1].enabled = false;
  assert.equal(first(), 'labring/FastGPT');
  goal.must = [{ key: 'language', value: 'Python' }];
  assert.equal(first(), 'infiniflow/ragflow');
  goal.must = [{ key: 'unrecognized', value: true }];
  assert.ok(rankExamples(goal).every((item) => item.conditions[0].status === 'unknown'));
  goal.exclude = ['labring'];
  assert.equal(rankExamples(goal).length, 3);
});

test('guest turn never fetches, history carries the latest names and conditions within chat limits', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', () => { throw Error('unexpected request'); });
  let match;
  await runMatch({ authenticated: false, text: 'rag', signal: new AbortController().signal, update: (turn) => { match = turn; } });
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal(match.candidates.length, 4);
  const history = chatHistory([
    ...Array(45).fill({ role: 'user', content: '内容' }),
    { role: 'assistant', content: '' },
    { role: 'assistant', content: '', match },
  ], '哪个？');
  assert.equal(history.length, 40);
  assert.ok(history.every((m) => m.content));
  assert.match(history.at(-2).content, /infiniflow\/ragflow.*self_hosted=docker/);
  assert.deepEqual(history.at(-1), { role: 'user', content: '哪个？' });
});

test('sample matrix honors selected order, labels exports and never assigns evidence to unknown repos', () => {
  const keys = ['langgenius/dify', 'infiniflow/ragflow'];
  const demo = exampleComparison([...keys, 'unknown/project']);
  assert.deepEqual(demo.repos.map((r) => r.fullName), keys);
  assert.equal(demo.dimensions.length, 8);
  assert.equal(demo.cells.length, 16);
  assert.ok(demo.cells.every((c) => c.evidence[0].snippet.includes('演示')));
  assert.match(comparisonMarkdown(demo), /离线示例/);
  assert.doesNotMatch(comparisonMarkdown(demo), /结果由 AI/);
  assert.equal(exampleComparison([]).cells.length, 24);
});

test('authenticated reranking saves conditions with CSRF before matching the same idea', async (t) => {
  const calls = [];
  const structured = exampleRequirement();
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    calls.push(url);
    if (url.endsWith('/csrf')) return Response.json({ token: 'test' });
    if (init.method === 'PATCH') {
      assert.equal(init.headers['X-XSRF-TOKEN'], 'test');
      assert.deepEqual(JSON.parse(init.body), { structured });
      return new Response(null, { status: 204 });
    }
    assert.deepEqual(JSON.parse(init.body), { ideaId: 7, structured });
    return new Response('event: parsed\ndata: ' + JSON.stringify({ requirement: structured }) +
      '\n\nevent: done\ndata: {"total":0,"cached":true}\n\n');
  });
  let match;
  await runMatch({ authenticated: true, text: 'rag', ideaId: 7, structured, signal: new AbortController().signal,
    update: (turn) => { match = turn; } });
  assert.deepEqual(calls, ['/api/auth/csrf', '/api/ideas/7', '/ai/match']);
  assert.equal(match.ideaId, 7);
  assert.equal(match.done.cached, true);
});

test('workspace SSE and account writes report 401 without navigation', async (t) => {
  const options = { redirectOnUnauthorized: false };
  t.mock.method(globalThis, 'fetch', async (url) => url.endsWith('/csrf')
    ? Response.json({ token: 'test' }) : new Response(null, { status: 401 }));
  globalThis.window = { location: { href: '/current' } };
  try {
    for (const stream of [streamChat, streamMatch, streamCompare]) {
      await assert.rejects(stream({}, {}, undefined, options), { status: 401 });
    }
    await assert.rejects(shareComparison(1, options), { status: 401 });
    await assert.rejects(saveIdeaConditions(1, exampleRequirement(), options), { status: 401 });
    assert.equal(window.location.href, '/current');
  } finally {
    delete globalThis.window;
  }
});
