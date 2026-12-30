import test from 'node:test';
import assert from 'node:assert/strict';

test('opening and acknowledged actions do not wait for slow checkpoints; local saving still completes', async () => {
  const events = [], writes = [];
  let checkpoint;
  const nativeFetch = async input => {
    if (input === '/api/auth/guest') return Response.json({ user: { id: 'test-guest' }, exists: true });
    if (input === '/api/auth/guest/checkpoint') return checkpoint || new Response(null, { status: 304 });
    return Response.json({ accepted: true });
  };
  const database = { transaction() {
    const transaction = { objectStore() { return { put(blob, id) {
      writes.push({ blob, id }); queueMicrotask(() => transaction.oncomplete?.());
    } }; } };
    return transaction;
  } };
  globalThis.window = { fetch: nativeFetch, addEventListener() {}, dispatchEvent: e => events.push(e.type) };
  globalThis.document = { addEventListener() {} };
  globalThis.location = { href: 'https://ampilot.test/', origin: 'https://ampilot.test' };
  globalThis.indexedDB = { open() {
    const request = { result: database };
    queueMicrotask(() => request.onsuccess()); return request;
  } };
  const oldInterval = globalThis.setInterval;
  globalThis.setInterval = () => 0;
  try {
    const { prepareGuestWorkspace, saveGuestWorkspace } = await import('../../frontend/studio/lib/guest-workspace.ts');
    let releaseOpening;
    checkpoint = new Promise(resolve => { releaseOpening = resolve; });
    const opening = await Promise.race([
      prepareGuestWorkspace().then(() => 'opened'),
      new Promise(resolve => setTimeout(() => resolve('blocked by checkpoint'), 100)),
    ]);
    assert.equal(opening, 'opened');
    assert.ok(writes.some(w => w.id === '__storage-probe__'));
    releaseOpening(new Response(null, { status: 304 }));
    checkpoint = undefined;
    await saveGuestWorkspace();
    let release;
    checkpoint = new Promise(resolve => { release = resolve; });
    const result = await Promise.race([
      window.fetch('/api/studio/threads/test/messages', { method: 'POST' }),
      new Promise(resolve => setTimeout(() => resolve('blocked by checkpoint'), 100)),
    ]);
    assert.notEqual(result, 'blocked by checkpoint');
    assert.deepEqual(await result.json(), { accepted: true });
    assert.equal(writes.some(w => w.id === 'test-guest'), false);
    release(new Response('saved research', { headers: { ETag: 'v1' } }));
    checkpoint = undefined;
    await saveGuestWorkspace();
    assert.equal(await writes.find(w => w.id === 'test-guest').blob.text(), 'saved research');
    assert.ok(events.includes('ampilot-local-save-ok'));
  } finally {
    globalThis.setInterval = oldInterval;
  }
});
