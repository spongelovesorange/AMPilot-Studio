import test from 'node:test';
import assert from 'node:assert/strict';
import { createCoalescedRefresh } from '../../frontend/studio/lib/research-events.ts';

function deferred() {
  let resolve, reject;
  const promise = new Promise((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

test('a burst of material events produces one trailing snapshot without overlapping requests', async () => {
  const calls = [], gates = [];
  let running = 0, maximum = 0;
  const refresh = createCoalescedRefresh(async key => {
    calls.push(key); running++; maximum = Math.max(maximum, running);
    const gate = deferred(); gates.push(gate);
    await gate.promise;
    running--;
  });
  const first = refresh.refresh('thread-a');
  const burst = Array.from({ length: 100 }, () => refresh.refresh('thread-a'));
  assert.equal(calls.length, 1);
  gates[0].resolve();
  await first;
  // The first request completes for its caller even while the next is pending.
  assert.equal(calls.length, 2);
  assert.equal(running, 1);
  gates[1].resolve();
  await Promise.all(burst);
  assert.equal(calls.length, 2);
  assert.equal(maximum, 1);
});

test('a completion event arriving during a follow-up snapshot still gets fresh saved state', async () => {
  const gates = [];
  let serverVersion = 1, savedVersion = 0;
  const refresh = createCoalescedRefresh(async () => {
    const version = serverVersion, gate = deferred(); gates.push(gate);
    await gate.promise; savedVersion = version;
  });
  const first = refresh.refresh('thread-a');
  serverVersion = 2;
  const second = refresh.refresh('thread-a');
  gates[0].resolve(); await first;
  serverVersion = 3;
  const terminal = refresh.refresh('thread-a');
  gates[1].resolve(); await second;
  assert.equal(savedVersion, 2);
  gates[2].resolve(); await terminal;
  assert.equal(savedVersion, 3);
});

test('navigation starts the new thread immediately and cancels queued work for the previous view', async () => {
  const calls = [], gates = [];
  const refresh = createCoalescedRefresh(async key => {
    calls.push(key); const gate = deferred(); gates.push(gate); await gate.promise;
  });
  const old = refresh.refresh('thread-a');
  const queued = refresh.refresh('thread-a');
  refresh.invalidate();
  const next = refresh.refresh('thread-b');
  await queued;
  assert.deepEqual(calls, ['thread-a', 'thread-b']);
  gates[1].resolve(); await next;
  gates[0].reject(new Error('old view is gone')); await old;
  assert.deepEqual(calls, ['thread-a', 'thread-b']);
});

test('a failed snapshot cannot swallow a queued final refresh, and failures remain observable', async () => {
  const gates = [];
  const refresh = createCoalescedRefresh(async () => {
    const gate = deferred(); gates.push(gate); await gate.promise;
  });
  const first = refresh.refresh('thread-a');
  const failure = assert.rejects(first, /temporary outage/);
  const final = refresh.refresh('thread-a');
  gates[0].reject(new Error('temporary outage')); await failure;
  assert.equal(gates.length, 2);
  gates[1].resolve(); await final;
});
