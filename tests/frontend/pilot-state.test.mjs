import test from 'node:test';
import assert from 'node:assert/strict';
import { derivePilotState, isFreshCompletion, effectiveMotion } from '../../frontend/studio/lib/pilot-state.ts';

const task = (status = 'running') => ({ id: 'task-current', status });
const event = (kind, name, taskId = 'task-current') => ({ task_id: taskId, kind, data: { name } });

test('a previous task cannot show an active search in a new response', () => {
  assert.equal(derivePilotState(task(), [event('tool.started', 'search_papers_online', 'task-old')], []), 'thinking');
});
test('real tool starts select poses, and completed/failed tools relinquish the pose', () => {
  for (const [name, pose] of [['search_papers_online', 'searching'], ['read_source', 'reading'], ['evaluate_candidates', 'analyzing'], ['save_document', 'writing']]) {
    const events = [event('tool.started', name)];
    assert.equal(derivePilotState(task(), events, []), pose);
    for (const kind of ['tool.completed', 'tool.failed']) assert.equal(derivePilotState(task(), [...events, event(kind, name)], []), 'thinking');
  }
});
test('prose and unknown tools cannot invent scientific activity', () => {
  assert.equal(derivePilotState(task(), [{ ...event('research.progress'), data: { text: 'Searching papers' } }], []), 'thinking');
  assert.equal(derivePilotState(task(), [event('tool.started', 'unrecognized')], []), 'thinking');
  assert.equal(derivePilotState(task(), [event('tool.started', 'read_source'), event('research.progress')], []), 'reading');
});
test('stop, failure, and waiting take priority over old tool events or completion', () => {
  const events = [event('tool.started', 'search_papers_online')];
  for (const [status, pose] of [['failed', 'error'], ['cancelled', 'paused'], ['interrupted', 'paused'], ['waiting', 'waiting']]) {
    assert.equal(derivePilotState(task(status), events, [], true), pose);
  }
  assert.equal(derivePilotState(task('completed'), events, [{ status: 'pending' }], true), 'waiting');
  assert.equal(derivePilotState(task('running'), events, [{ status: 'pending' }]), 'searching');
});
test('archived completed responses stay at rest; a fresh completion can briefly celebrate', () => {
  assert.equal(derivePilotState(task('completed'), [], []), 'idle');
  assert.equal(derivePilotState(task('completed'), [], [], true), 'complete');
  assert.equal(derivePilotState(undefined, [], []), 'idle');
  assert.equal(isFreshCompletion(task(), task('completed')), true);
  assert.equal(isFreshCompletion(task('waiting'), task('completed')), false);
  assert.equal(isFreshCompletion(undefined, task('completed')), false);
  assert.equal(isFreshCompletion(task(), { id: 'different-task', status: 'completed' }), false);
  assert.equal(isFreshCompletion(task('completed'), task('completed')), false);
  assert.equal(isFreshCompletion(task(), task('failed')), false);
});
test('device reduced motion always wins over saved playful preferences', () => {
  for (const preference of ['full', 'gentle', 'off', 'unknown']) assert.equal(effectiveMotion(preference, true), 'off');
  assert.equal(effectiveMotion('off', false), 'off');
  assert.equal(effectiveMotion('gentle', false), 'gentle');
  assert.equal(effectiveMotion('full', false), 'full');
});
