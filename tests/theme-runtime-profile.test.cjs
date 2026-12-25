/* Run: node --test tests/theme-runtime-profile.test.cjs — theme audit 2026-10-28: profile mode rules. */
const { test } = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const staticDir = path.join(__dirname, '../lightning/ui/static');

function boot({ theme = 'lightning-default', owned = '', status = 204, night = null, dark = false, parts = {} } = {}) {
  const windowEvents = {}, events = {}, memory = new Map(), posts = [];
  const attrs = new Map();
  const root = { dataset: {}, setAttribute(k, v) { attrs.set(k, String(v)); }, getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    removeAttribute(k) { attrs.delete(k); }, get attributes() { return [...attrs].map(([name, value]) => ({ name, value })); } };
  const metas = { 'meta[name=lightning-theme]': { content: theme }, 'meta[name=lightning-owned]': { content: owned } };
  if (night !== null) metas['meta[name=lightning-follow-night]'] = { content: night };
  const statusEl = { textContent: '' };
  const box = { value: '', addEventListener(type, fn) { this[type] = fn; } };
  const row = { hidden: true, querySelector: s => s === 'select' ? box : null };
  const document = { documentElement: root, querySelectorAll: s => s === '[data-theme-night]' ? [row] : [],
    querySelector: s => metas[s] || parts[s] || (s === '[data-theme-status]' ? statusEl : null),
    createElement: () => ({}), addEventListener(type, fn) { events[type] = fn; } };
  const window = { addEventListener(type, fn) { windowEvents[type] = fn; }, dispatchEvent(e) { windowEvents[e.type]?.(e); } };
  const localStorage = { getItem: k => memory.get(k) ?? null, setItem: (k, v) => memory.set(k, v) };
  const fetch = async (url, opts) => { posts.push(url + ' ' + String(opts.body)); return { ok: status < 300, status }; };
  const matchMedia = query => ({ matches: query.includes('dark') && dark, addEventListener() {} });
  class CustomEvent { constructor(type, init) { this.type = type; this.detail = init && init.detail; } }
  window.matchMedia = matchMedia;
  const context = vm.createContext({ document, window, localStorage, fetch, CustomEvent, setTimeout: fn => fn(),
    URLSearchParams, matchMedia });
  vm.runInContext(fs.readFileSync(path.join(staticDir, 'themes.generated.js'), 'utf8'), context);
  vm.runInContext(fs.readFileSync(path.join(staticDir, 'theme-runtime.js'), 'utf8'), context);
  return { window, root, memory, posts, windowEvents, statusEl, events, box, row };
}
const settle = () => new Promise(r => setImmediate(r));

test('a paid theme being tried is never written to the browser store', async () => {
  const app = boot({ status: 402 });
  app.window.LightningTheme.set('nile');
  await settle(); await settle();
  assert.equal(app.root.dataset.theme, 'nile');
  assert.equal(app.memory.get('lightning_theme'), undefined);
});

test('trying a night version points at the Buy row of its day theme, and leaves the code field closed', async () => {
  for (const id of ['christmas', 'christmas-night']) {
    let shown = 0;
    const codes = { open: false, querySelector: () => null };
    const app = boot({ status: 402, parts: { '[data-play-offer="christmas"]': { scrollIntoView() { shown += 1; } },
      'details.theme-unlock': codes } });
    app.window.LightningTheme.set(id);
    await settle(); await settle();
    assert.equal(shown, 1, id);
    assert.equal(codes.open, false, id);
  }
});

test('on the phone the pop-up says a theme is being tried, and its Buy is the theme\'s own Buy', async () => {
  for (const id of ['christmas', 'christmas-night']) {
    const said = [];
    let bought = 0;
    const app = boot({ status: 402, parts: { '[data-play-offer]': {}, '[data-play-offer="christmas"]': { scrollIntoView() {} },
      '[data-play-offer="christmas"] form': { requestSubmit() { bought += 1; } } } });
    app.window.lightningToast = (text, action, act) => said.push([text, action, act]);
    app.window.LightningTheme.set(id);
    await settle(); await settle();
    assert.deepEqual(said.map(x => x.slice(0, 2)), [['Trying Christmas for this session.', 'Buy']]);
    said[0][2]();
    assert.equal(bought, 1);
    assert.equal(app.statusEl.textContent, '');
  }
});

test('while Google Play has not answered, trying a theme offers no Buy and leaves the code field closed', async () => {
  const said = [], codes = { open: false, querySelector: () => null };
  const app = boot({ status: 402, parts: { '[data-play-box]': {}, 'details.theme-unlock': codes } });
  app.window.lightningToast = (text, action) => said.push([text, action]);
  app.window.LightningTheme.set('christmas');
  await settle(); await settle();
  assert.deepEqual(said, [['Trying Christmas for this session.', '']]);
  assert.equal(codes.open, false);
});

test('a kept theme is written to the browser store only after the profile saved it', async () => {
  const app = boot();
  app.window.LightningTheme.set('royal-obsidian-gold');
  assert.equal(app.memory.get('lightning_theme'), undefined);
  await settle(); await settle();
  assert.equal(app.memory.get('lightning_theme'), 'royal-obsidian-gold');
});

test('quick changes send one save, for the last theme', async () => {
  const app = boot();
  app.window.LightningTheme.set('royal-obsidian-gold');
  app.window.LightningTheme.set('lightning-default');
  app.window.LightningTheme.set('royal-obsidian-gold');
  await settle(); await settle(); await settle();
  assert.equal(app.posts.length, 1);
  assert.match(app.posts[0], /^\/settings\/theme theme=royal-obsidian-gold/);
});

test('another tab cannot put an unowned paid theme on this profile', () => {
  const app = boot();
  app.windowEvents.storage({ key: 'lightning_theme', newValue: 'nile' });
  assert.equal(app.root.dataset.theme, 'lightning-default');
  const owner = boot({ owned: 'nile' });
  owner.windowEvents.storage({ key: 'lightning_theme', newValue: 'nile' });
  assert.equal(owner.root.dataset.theme, 'nile');
});

test('the night choice comes from the profile and is saved there, not in the browser', async () => {
  const app = boot({ theme: 'dendera', owned: 'dendera', night: '1', dark: true });
  assert.equal(app.root.dataset.theme, 'dendera-night');
  app.events.DOMContentLoaded();
  assert.equal(app.box.value, 'follow');
  assert.equal(app.row.hidden, false);
  app.box.value = 'day'; app.box.change();
  await settle();
  assert.equal(app.root.dataset.theme, 'dendera');
  assert.match(app.posts.at(-1), /^\/settings\/theme\/night on=0/);
  assert.equal(app.memory.get('lightning_theme_follow_night'), undefined);
  const off = boot({ theme: 'dendera', owned: 'dendera', night: '0', dark: true });
  assert.equal(off.root.dataset.theme, 'dendera');
});

test('night can be chosen on a light computer, and back to following it (IV-10F7)', async () => {
  const app = boot({ theme: 'dendera', owned: 'dendera', night: 'night', dark: false });
  assert.equal(app.root.dataset.theme, 'dendera-night');
  app.events.DOMContentLoaded();
  assert.equal(app.box.value, 'night');
  app.box.value = 'follow'; app.box.change();
  await settle();
  assert.equal(app.root.dataset.theme, 'dendera');  // the computer is light
  assert.match(app.posts.at(-1), /^\/settings\/theme\/night on=1/);
  app.box.value = 'night'; app.box.change();
  await settle();
  assert.equal(app.root.dataset.theme, 'dendera-night');
  assert.match(app.posts.at(-1), /^\/settings\/theme\/night on=night/);
});
