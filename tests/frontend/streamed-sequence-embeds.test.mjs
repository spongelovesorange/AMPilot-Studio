import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

// Exercise the component's actual DOM effect. Simulating text replacement means
// every streaming pass sees a fresh frame, exactly as v-html would create it.
const source = readFileSync(new URL('../../frontend/studio/components/Markdown.vue', import.meta.url), 'utf8');
const effect = source.slice(source.indexOf('async function fillSequenceFrames()'), source.indexOf('onMounted(fillSequenceFrames)'));
const javascript = ts.transpileModule(effect, { compilerOptions: { target: ts.ScriptTarget.ES2022 } }).outputText;
function harness(nextTick = async () => {}, response = { ok: true, status: 200, text: async () => '<svg>saved map</svg>' }) {
  const props = { embedSequences: true, streaming: true };
  let calls = 0, scans = 0;
  const frame = { dataset: { embedSrc: '/api/studio/threads/test/sequence-embeds/map' }, srcdoc: '',
    removed: false, replacement: null, remove() { this.removed = true; }, replaceWith(note) { this.replacement = note; } };
  const root = { querySelectorAll() { scans++; return frame.dataset.embedSrc ? [frame] : []; } };
  const fetch = async () => { calls++; return response; };
  const fill = new Function('props', 'nextTick', 'element', 'fullBody', 'sectionBody', 'focusBody', 'fetch', 'document', 'zh',
    javascript + '\nreturn fillSequenceFrames;')(props, nextTick, value => value, { value: root }, {}, {}, fetch,
      { createElement: () => ({}) }, { value: false });
  return { props, frame, fill, get calls() { return calls; }, get scans() { return scans; } };
}

test('streaming a map link never repeatedly downloads its embed; completion loads it once', async () => {
  const h = harness();
  for (let i = 0; i < 100; i++) {
    h.frame.dataset.embedSrc = '/api/studio/threads/test/sequence-embeds/map';
    await h.fill();
  }
  assert.equal(h.calls, 0);
  assert.equal(h.scans, 0);
  h.props.streaming = false;
  await h.fill(); await h.fill();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.calls, 1);
  assert.equal(h.frame.srcdoc, '<svg>saved map</svg>');
  assert.equal(h.frame.removed, false, 'A real reference map remains embedded');
});

test('a new streaming update during the DOM tick does not start an obsolete embed fetch', async () => {
  let release;
  const h = harness(() => new Promise(resolve => { release = resolve; }));
  h.props.streaming = false;
  const filling = h.fill();
  h.props.streaming = true;
  release(); await filling;
  assert.equal(h.calls, 0);
});

test('a saved concept without DNA removes only its optional map frame', async () => {
  const h = harness(undefined, { ok: true, status: 204, text: async () => assert.fail('A concept has no map HTML') });
  h.props.streaming = false;
  await h.fill(); await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.frame.removed, true);
  assert.equal(h.frame.srcdoc, '');
  assert.equal(h.frame.replacement, null, 'An intentional concept is not a failed map');
});

test('a genuinely unavailable sequence still shows the recoverable failure note', async () => {
  const h = harness(undefined, { ok: false, status: 404 });
  h.props.streaming = false;
  await h.fill(); await new Promise(resolve => setImmediate(resolve));
  assert.equal(h.frame.removed, false);
  assert.equal(h.frame.replacement.className, 'sequence-frame-failed');
  assert.match(h.frame.replacement.textContent, /could not be loaded/);
});
