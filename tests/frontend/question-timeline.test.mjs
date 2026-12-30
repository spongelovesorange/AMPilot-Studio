import test from 'node:test';
import assert from 'node:assert/strict';
import { questionIsReady, withQuestionTurns } from '../../frontend/studio/lib/question-timeline.ts';

test('a saved question becomes actionable only after its originating turn finishes', () => {
  const pending = { id: 'q', task_id: 'owner', status: 'pending' };
  for (const status of ['queued', 'running']) {
    assert.equal(questionIsReady(pending, [{ id: 'owner', status }]), false);
    assert.equal(questionIsReady({ ...pending, status: 'answered' }, [{ id: 'owner', status }]), true);
  }
  for (const status of ['waiting', 'completed', 'failed', 'cancelled', 'interrupted']) {
    assert.equal(questionIsReady(pending, [{ id: 'owner', status }]), true);
  }
  assert.equal(questionIsReady(pending, [{ id: 'other', status: 'running' }]), true);
  assert.equal(questionIsReady(pending, []), true);
});

const user = (id, task, created) => ({ id, task_id: task, role: 'user', created });
const question = { id: 'q', task_id: 'original', status: 'answered', created: '02', updated: '09' };

test('a question from a cancelled or replyless turn stays before its answer and later prompts', () => {
  const messages = [user('prompt', 'original', '01'), user('answer', 'next', '03')];
  const expected = ['prompt', 'question-turn-original', 'answer'];
  assert.deepEqual(withQuestionTurns(messages, [question]).map(m => m.id), expected);
  messages.push(user('later', 'last', '04'));
  const timeline = withQuestionTurns(messages, [question]);
  assert.deepEqual(timeline.map(m => m.id), [...expected, 'later']);
  assert.equal(timeline[1].questions[0], question);
  assert.equal(messages.length, 3);
});

test('live, pending and superseded cards keep the same anchor and render once', () => {
  const messages = [user('prompt', 'original', '01'), user('later', 'next', '03')];
  for (const status of ['pending', 'answered', 'superseded']) {
    const timeline = withQuestionTurns(messages, [{ ...question, status }]);
    assert.equal(timeline[1].role, 'question');
    assert.equal(timeline.filter(m => m.role === 'question').length, 1);
  }
  messages.splice(1, 0, { id: 'reply', task_id: 'original', role: 'assistant' });
  assert.deepEqual(withQuestionTurns(messages, [question]), messages);
});

test('an imported card with no owner uses its creation time, never answer time or end of chat', () => {
  const messages = [user('before', 'a', '01'), user('after', 'b', '03')];
  assert.deepEqual(withQuestionTurns(messages, [question]).map(m => m.id),
    ['before', 'question-turn-original', 'after']);
});
