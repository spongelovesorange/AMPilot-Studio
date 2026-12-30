import assert from 'node:assert/strict';
import test from 'node:test';
import { approveTransfer } from '../../frontend/studio/lib/model-transport.ts';

const a = { id: 'source_a', label: 'Source A', unencrypted: true };
const b = { id: 'source_b', label: '来源 B', unencrypted: true };
function store() {
  const saved = new Map();
  return { getItem: key => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) };
}

test('HTTPS and ordinary models never request permission for HTTP', () => {
  for (const source of [null, { ...a, unencrypted: false }]) {
    assert.equal(approveTransfer(source, false, store(), assert.fail), true);
  }
});

test('a declined send grants no permission, and acceptance is scoped to the source and account', () => {
  const account = store();
  assert.equal(approveTransfer(a, false, account, text => {
    assert.match(text, /Source A.*unencrypted HTTP/);
    assert.match(text, /chat history and attachment/);
    return false;
  }), false);
  assert.equal(approveTransfer(a, false, account, () => true), true);
  assert.equal(approveTransfer(a, true, account, assert.fail), true);
  assert.equal(approveTransfer(b, true, account, text => {
    assert.match(text, /HTTP.*来源 B/);
    assert.match(text, /对话记录和附件/);
    return false;
  }), false);
  assert.equal(approveTransfer(a, false, store(), () => false), false);
});
