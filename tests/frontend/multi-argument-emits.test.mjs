import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const APP = new URL('../../frontend/studio/components/App.vue', import.meta.url);
const source = readFileSync(APP, 'utf8');

// In an inline template handler Vue binds `$event` to the FIRST emitted argument, not to
// the list of them. `@answer="handler(q, ...$event)"` therefore spreads a STRING, and a
// string spreads into its characters.
//
// This shipped. Answering a card with 16 条 sent {"text":"1","approved_deliverables":"6"},
// the server refused it 422, and the researcher saw "Could not process the request (422)"
// with their answer still sitting on screen -- every card answer in the interface, not just
// a brief with edited deliverables. The typecheck passed: the cast said the spread was a
// tuple and nothing checks a cast against what Vue actually passes.
test('an emit with two payload arguments is not read through ...$event', () => {
  const spreads = source.match(/@[a-z-]+="[^"]*\.\.\.\(?\$event/g) || [];
  assert.deepEqual(spreads, [],
    'a handler spreads $event, which is the first emitted argument and not the list of them: '
    + spreads.join(' | '));
});

test('the answer handler takes the arguments the card emits', () => {
  const handlers = source.match(/@answer="[^"]*"/g) || [];
  assert.ok(handlers.length >= 2, 'question cards render with assistant messages or in their own anchored turn; found ' + handlers.length);
  for (const handler of handlers) {
    assert.match(handler, /=>\s*answerQuestion\(/,
      'an arrow function is what receives every emitted argument: ' + handler);
  }
});

test('spreading a string is what went wrong, and it is worth keeping visible', () => {
  // The exact failure, reproduced: this is why the server saw text "1" and
  // approved_deliverables "6".
  const answer = '16 条';
  assert.deepEqual([...answer].slice(0, 2), ['1', '6']);
});
