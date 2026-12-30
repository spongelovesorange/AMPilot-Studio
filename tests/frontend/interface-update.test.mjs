import test from 'node:test';
import assert from 'node:assert/strict';
import { watchInterfaceUpdate } from '../../frontend/studio/lib/interface-update.ts';

const shell = name => `<script type="module" crossorigin src="/studio/assets/index-${name}.js"></script>`;
const html = body => new Response(body, { headers: { 'content-type': 'text/html; charset=utf-8' } });
const flush = () => new Promise(resolve => setImmediate(resolve));

// The browser supplies these two DOM methods. No navigation or live requests.
function tab(t, initial = shell('old_1'), hidden = false) {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout', 'setInterval'] });
  const page = markup => Object.assign(new EventTarget(), {
    hidden,
    querySelector() {
      const src = markup.match(/<script type="module"[^>]* src="([^"]+)"/)?.[1];
      return src ? { getAttribute: () => src } : null;
    },
  });
  const originals = { window: globalThis.window, document: globalThis.document, DOMParser: globalThis.DOMParser };
  globalThis.window = new EventTarget();
  globalThis.document = page(initial);
  globalThis.DOMParser = class { parseFromString(markup) { return page(markup); } };
  const fetch = t.mock.method(globalThis, 'fetch', async () => html(initial));
  let notices = 0;
  const stop = watchInterfaceUpdate(() => notices++);
  t.after(() => { stop(); Object.assign(globalThis, originals); });
  return {
    fetch, stop, notices: () => notices, count: () => fetch.mock.callCount(),
    tick: ms => t.mock.timers.tick(ms),
    visible(value) { document.hidden = !value; document.dispatchEvent(new Event('visibilitychange')); },
    fire(name) { window.dispatchEvent(new Event(name)); },
  };
}

test('checks now and every two visible minutes, then notifies once and stops', async t => {
  const ui = tab(t);
  await flush();
  const [url, options] = ui.fetch.mock.calls[0].arguments;
  assert.equal(url, '/');
  assert.equal(options.mode, 'same-origin');
  assert.equal(options.cache, 'no-store');
  assert.equal(options.redirect, 'error');
  ui.tick(119_999);
  assert.equal(ui.count(), 1);
  ui.fetch.mock.mockImplementation(async () => html(shell('fresh-2')));
  ui.tick(1);
  await flush();
  assert.equal(ui.notices(), 1);
  ui.tick(240_000); ui.fire('focus'); ui.fire('online'); ui.visible(true);
  assert.equal(ui.count(), 2);
  assert.equal(ui.notices(), 1);
});

test('hidden pages stay idle, and focus, online and visibility share one request', async t => {
  const ui = tab(t, shell('initial'), true);
  ui.tick(240_000); ui.fire('focus');
  assert.equal(ui.count(), 0);
  ui.visible(true); ui.fire('focus'); ui.fire('online');
  await flush();
  ui.fire('focus');
  assert.equal(ui.count(), 1);
  ui.tick(5000); ui.fire('online');
  await flush();
  assert.equal(ui.count(), 2);
  ui.visible(false); ui.tick(240_000);
  assert.equal(ui.count(), 2);
});

test('a development entry does not start a watcher', t => {
  const ui = tab(t, '<script type="module" src="/main.ts"></script>');
  ui.tick(240_000); ui.fire('focus');
  assert.equal(ui.count(), 0);
});

test('login pages, other origins, HTTP errors and outages cannot trigger an update', async t => {
  const ui = tab(t);
  await flush();
  for (const result of [
    () => html('<form>Sign in</form>'),
    () => html(shell('other').replace('/studio/', 'https://other.invalid/studio/')),
    () => new Response(shell('other'), { status: 503, headers: { 'content-type': 'text/html' } }),
    () => new Response(shell('other')),
    () => { throw new TypeError('offline'); },
  ]) {
    ui.fetch.mock.mockImplementation(result);
    ui.tick(5000); ui.fire('focus'); await flush();
    assert.equal(ui.notices(), 0);
  }
  ui.fetch.mock.mockImplementation(() => html(shell('recovered')));
  ui.tick(5000); ui.fire('online'); await flush();
  assert.equal(ui.notices(), 1);
});

test('timeouts allow another check and unmount aborts a slow response without a late notice', async t => {
  const ui = tab(t);
  await flush();
  ui.fetch.mock.mockImplementation((_, { signal }) => new Promise((_, reject) =>
    signal.addEventListener('abort', () => reject(signal.reason))));
  ui.tick(5000); ui.fire('focus'); ui.tick(6000); ui.fire('online');
  assert.equal(ui.count(), 2);
  ui.tick(2000); await flush();
  assert.equal(ui.fetch.mock.calls[1].arguments[1].signal.aborted, true);
  let resolve;
  ui.fetch.mock.mockImplementation(() => new Promise(done => { resolve = done; }));
  ui.fire('online'); ui.stop();
  assert.equal(ui.fetch.mock.calls[2].arguments[1].signal.aborted, true);
  resolve(html(shell('too-late'))); await flush();
  assert.equal(ui.notices(), 0);
});
