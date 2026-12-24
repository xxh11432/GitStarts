// Component regression, no browser or external service. Run from frontend with jsdom available on NODE_PATH.
const { JSDOM } = require('jsdom');
const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const ts = require('typescript');
const fs = require('node:fs');

const env = new JSDOM('<div id="root"></div>', { url: 'https://example.invalid/me' });
Object.assign(globalThis, { window: env.window, document: env.window.document, IS_REACT_ACT_ENVIRONMENT: true });
const { createRoot } = require('react-dom/client');
const { act, createElement } = require('react');

// Compile the existing TS/TSX entries in-memory with the same @/ alias as tsconfig.
function load(name) {
  const absolute = path.resolve(__dirname, '..', name);
  const filename = fs.existsSync(absolute + '.tsx') ? absolute + '.tsx' : absolute + '.ts';
  const code = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    fileName: filename,
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS,
      esModuleInterop: true, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  Function('require', 'exports', code)(key =>
    key.startsWith('@/') ? load(key.slice(2)) : key.startsWith('./')
      ? load(path.join(path.dirname(name), key)) : require(key), exports);
  return exports;
}
const Page = load('components/me/IdentityBindings').default;
const button = title => Array.from(document.querySelectorAll('button')).find(b => b.textContent === title);
const click = title => act(async () => {
  const b = button(title);
  assert.ok(b && !b.disabled, title);
  b.click();
});
const fill = (id, value) => act(async () => {
  const field = document.getElementById(id);
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(field, value);
  field.dispatchEvent(new window.Event('input', { bubbles: true }));
});

test('changes discard old challenges, cancel is local, pairing needs explicit confirmation', async () => {
  const root = createRoot(document.getElementById('root'));
  let writes = 0;
  let recent = true;
  const providers = ['github'];
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push(url);
    if (url.endsWith('/auth/csrf')) return Response.json({ token: crypto.randomUUID() });
    if (url.endsWith('/identities')) return Response.json({ recent, providers });
    assert.ok(init.headers.get('X-XSRF-TOKEN'));
    if (url.endsWith('/phone/send')) return Response.json({
      challengeId: crypto.randomUUID(), expiresIn: 300, retryAfter: 60,
    });
    if (url.endsWith('/phone/bind')) return Response.json({}, { status: 409 });
    if (url.endsWith('/pair/start')) return Response.json({
      pairingCode: 'X'.repeat(12), expiresIn: 300,
    });
    if (url.endsWith('/pair/confirm')) {
      writes++;
      providers.push('wechat');
      return new Response(null, { status: 204 });
    }
    throw Error('Unexpected request');
  };
  try {
    await act(async () => root.render(createElement(Page)));
    await click('绑定手机号');
    assert.ok(button('获取验证码').disabled);
    await fill('bind-phone', '13' + '0'.repeat(9));
    await click('获取验证码');
    assert.ok(document.getElementById('bind-code'));
    await fill('bind-phone', '13' + '1'.repeat(9));
    assert.equal(document.getElementById('bind-code'), null);
    await click('获取验证码');
    await fill('bind-code', '0'.repeat(6));
    await click('确认绑定');
    assert.ok(document.body.textContent.includes('不会合并'));
    const before = calls.length;
    await click('取消');
    assert.equal(calls.length, before);
    await click('绑定微信');
    await click('生成配对码');
    assert.ok(button('确认绑定').disabled);
    await fill('bind-proof', 'Y'.repeat(12));
    assert.equal(writes, 0);
    await click('确认绑定');
    assert.equal(writes, 1);
    assert.equal(button('绑定微信'), undefined);
    recent = false;
    await click('刷新状态');
    assert.ok(button('绑定手机号').disabled);
    assert.ok(document.querySelector('a').getAttribute('href').startsWith('/api/auth/github/login'));
  } finally {
    await act(async () => root.unmount());
    window.close();
  }
});
