import test from 'node:test';
import assert from 'node:assert/strict';
import { applyResearchEvent, mergeResearchSnapshot, mergeResearchActivity, createStreamRecovery, groupUnattachedMilestones, resolvedRetryParents } from '../../frontend/studio/lib/research-events.ts';

test('a disconnected stream reconciles saved completion before reopening, even without onopen', async () => {
  const calls = [];
  let release, finished;
  const done = new Promise(resolve => { finished = resolve; });
  const recovery = createStreamRecovery(async () => {
    calls.push('refresh');
    await new Promise(resolve => { release = resolve; });
    calls.push('saved completion loaded');
  }, () => { calls.push('reconnect'); finished(); }, 1);
  recovery.start(); recovery.start();
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.deepEqual(calls, ['refresh']);
  release(); await done;
  assert.deepEqual(calls, ['refresh', 'saved completion loaded', 'reconnect']);
  recovery.cancel();
});

test('recovery retries an outage but never revives a closed or switched thread', async () => {
  let attempts = 0, reconnected = 0, release;
  const recovery = createStreamRecovery(async () => {
    if (++attempts === 1) throw new Error('server still restarting');
    await new Promise(resolve => { release = resolve; });
  }, () => { reconnected++; }, 1);
  recovery.start();
  await new Promise(resolve => setTimeout(resolve, 20));
  assert.equal(attempts, 2);
  recovery.cancel(); release();
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(reconnected, 0);
  assert.equal(attempts, 2);
});

const base = () => ({ thread: { id: 'thread-a' }, cursor: 10, messages: [], tasks: [{ id: 'task-a', status: 'running', created: '2026-09-12T00:00:00Z' }], sources: [{ id: 'source-a', excerpt: 'Large saved literature' }] });
const event = (seq, kind, data = {}, task_id = 'task-a') => ({ seq, thread_id: 'thread-a', task_id, kind, data, created: '2026-09-12T00:00:01Z' });

test('200 streamed answers update one message with no full snapshot or sidebar requests', () => {
  let state = base(); let snapshots = 0, lists = 0;
  const sources = state.sources;
  for (let seq = 11; seq < 211; seq++) {
    const update = applyResearchEvent(state, event(seq, 'answer.updated', { text: `Current answer ${seq}`, status: 'streaming' }), 'thread-a');
    state = update.state; snapshots += Number(update.refresh); lists += Number(update.refreshList);
  }
  assert.equal(snapshots, 0); assert.equal(lists, 0);
  assert.equal(state.messages.length, 1); assert.equal(state.messages[0].text, 'Current answer 210');
  assert.equal(state.sources, sources);
});

test('progress updates are local and private context diagnostics never enter the activity feed', () => {
  for (const kind of ['research.progress', 'tool.started', 'tool.completed', 'engine.started']) {
    const update = applyResearchEvent(base(), event(11, kind, { text: 'A real progress message' }), 'thread-a');
    assert.equal(update.refresh, false); assert.equal(update.refreshList, false); assert.equal(update.trace, true);
  }
  const diagnostic = applyResearchEvent(base(), event(11, 'engine.context', { input_characters: 100000 }), 'thread-a');
  assert.equal(diagnostic.trace, false); assert.equal(diagnostic.refresh, false);
});

test('material changes reconcile snapshots while task boundaries also refresh the sidebar', () => {
  for (const kind of ['artifact.updated', 'document.reviewed', 'research.updated', 'researcher_note.updated', 'question.created', 'attachment.added', 'decision.revoked', 'decision.recorded']) {
    const update = applyResearchEvent(base(), event(11, kind), 'thread-a');
    assert.equal(update.refresh, true); assert.equal(update.refreshList, false);
  }
  assert.equal(applyResearchEvent(base(), event(11, 'sources.updated', { count: 0 }), 'thread-a').refresh, false);
  assert.equal(applyResearchEvent(base(), event(11, 'sources.updated', { count: 2 }), 'thread-a').refresh, true);
  for (const kind of ['task.queued', 'task.completed', 'task.waiting', 'task.failed', 'task.cancelled', 'task.interrupted']) {
    const update = applyResearchEvent(base(), event(11, kind), 'thread-a');
    assert.equal(update.refresh, true); assert.equal(update.refreshList, true);
    assert.equal(update.state.tasks[0].status, kind.slice(5));
  }
});

test('older in-flight snapshots cannot replace streamed text or undo task completion', () => {
  let current = applyResearchEvent(base(), event(12, 'answer.updated', { text: 'Complete response', status: 'completed' }), 'thread-a').state;
  current = applyResearchEvent(current, event(13, 'task.completed'), 'thread-a').state;
  const old = { ...base(), cursor: 11, messages: [{ id: 'real-message-id', task_id: 'task-a', role: 'assistant', text: 'Partial', status: 'streaming', seq: 82, created: 'original-time' }] };
  const merged = mergeResearchSnapshot(old, current);
  assert.equal(merged.messages[0].text, 'Complete response'); assert.equal(merged.messages[0].status, 'completed');
  assert.equal(merged.messages[0].id, 'real-message-id'); assert.equal(merged.messages[0].seq, 82);
  assert.equal(merged.tasks[0].status, 'completed'); assert.equal(merged.cursor, 13);
  assert.equal(old.messages[0].text, 'Partial');
});

test('first streamed message survives a snapshot taken before it existed', () => {
  const current = applyResearchEvent(base(), event(12, 'answer.updated', { text: 'New content' }), 'thread-a').state;
  const merged = mergeResearchSnapshot(base(), current);
  assert.equal(merged.messages.length, 1); assert.equal(merged.messages[0].text, 'New content');
});

test('fresh server snapshot supplies canonical message identity and final document state', () => {
  const current = applyResearchEvent(base(), event(12, 'answer.updated', { text: 'Streamed text' }), 'thread-a').state;
  const fresh = { ...base(), cursor: 14, messages: [{ id: 'canonical', task_id: 'task-a', role: 'assistant', text: 'Final saved content', status: 'waiting' }], artifacts: [{ id: 'report' }] };
  const result = mergeResearchSnapshot(fresh, current);
  assert.equal(result.messages[0].id, 'canonical'); assert.equal(result.messages[0].text, 'Final saved content');
  assert.equal(result.artifacts[0].id, 'report'); assert.equal(result.cursor, 14);
});

test('duplicate, reordered, and previous-thread events cannot overwrite newer state', () => {
  const state = applyResearchEvent(base(), event(15, 'answer.updated', { text: 'Latest' }), 'thread-a').state;
  for (const row of [event(15, 'answer.updated', { text: 'Duplicate' }), event(12, 'answer.updated', { text: 'Old' }), { ...event(16, 'answer.updated', { text: 'Other task' }), thread_id: 'thread-b' }]) {
    const result = applyResearchEvent(state, row, 'thread-a');
    assert.equal(result.accepted, false); assert.equal(result.state, state);
  }
});

test('retry creates a new running task without mutating the failed attempt or duplicating its answer', () => {
  const state = { ...base(), tasks: [{ id: 'task-a', status: 'failed' }], messages: [{ id: 'old-answer', task_id: 'task-a', role: 'assistant', status: 'failed', text: 'Partial saved answer' }] };
  let update = applyResearchEvent(state, event(11, 'task.queued', { resumes_task_id: 'task-a' }, 'task-b'), 'thread-a');
  update = applyResearchEvent(update.state, event(12, 'answer.updated', { text: 'Resumed answer' }, 'task-b'), 'thread-a');
  assert.equal(update.state.tasks.length, 2); assert.equal(update.state.tasks[0].status, 'failed');
  assert.equal(update.state.messages.length, 2); assert.equal(update.state.messages[0].text, 'Partial saved answer');
});

test('activity reconciliation keeps events newer than a snapshot and excludes message/diagnostic payloads', () => {
  const rows = mergeResearchActivity([event(11, 'tool.started')], [event(10, 'tool.started'), event(12, 'research.progress'), event(13, 'engine.context'), event(14, 'answer.updated', { text: 'Private answer' })], 11);
  assert.deepEqual(rows.map(r => r.seq), [11, 12]);
});

test('a report being drafted and re-reviewed reaches the activity trace',()=>{
 // Assembling a report redrafts and re-reviews without starting another tool. Without
 // this kind in the trace, the activity line stayed on whatever tool last started --
 // "正在更新研究计划" -- for five minutes, and a first-time user read it as hung.
 const base={cursor:0};
 const drafted=applyResearchEvent(base,{thread_id:'t',seq:1,kind:'report.draft',
   data:{name:'assemble_research_report'}},'t');
 assert.equal(drafted.accepted,true);
 assert.equal(drafted.trace,true);
 const checking=applyResearchEvent(drafted.state,{thread_id:'t',seq:2,kind:'report.draft',
   data:{name:'assemble_research_report',review_pending:true}},'t');
 assert.equal(checking.trace,true);
 assert.equal(checking.state.cursor,2);
});


test('only an explicit retry that reaches an answer or a question clears the old failure notice', () => {
  const failed = { id: 'task-a', status: 'failed' };
  let state = { ...base(), tasks: [failed] };
  for (const [i, kind, data] of [
    [11, 'task.queued', { resumes_task_id: 'task-a' }],
    [12, 'task.started', {}],
    [13, 'task.failed', { error: 'Again' }],
  ]) {
    state = applyResearchEvent(state, event(i, kind, data, 'task-b'), 'thread-a').state;
    assert.equal(state.tasks[1].resumes_task_id, 'task-a');
    assert.equal(resolvedRetryParents(state.tasks).size, 0);
  }
  const other = { id: 'other', status: 'completed' };
  assert.equal(resolvedRetryParents([...state.tasks, other]).size, 0);
  for (const status of ['completed', 'waiting']) {
    const retry = { id: 'task-c', resumes_task_id: 'task-b', status };
    assert.deepEqual(resolvedRetryParents([...state.tasks, retry]), new Set(['task-a', 'task-b']));
  }
  assert.equal(failed.status, 'failed');
});

test('live and reloaded retry chains preserve unrelated stops and handle broken links', () => {
  const tasks = [
    { id: 'a', status: 'cancelled' }, { id: 'b', status: 'interrupted', resumes_task_id: 'a' },
    { id: 'unrelated', status: 'failed' }, { id: 'c', status: 'running', resumes_task_id: 'b' },
  ];
  const update = applyResearchEvent({ ...base(), tasks }, event(13, 'task.completed', {}, 'c'), 'thread-a');
  const reloaded = { ...base(), cursor: 13, tasks: [...tasks.slice(0, 3), { ...tasks[3], status: 'completed' }] };
  for (const rows of [update.state.tasks, mergeResearchSnapshot(reloaded, update.state).tasks]) {
    assert.deepEqual(resolvedRetryParents(rows), new Set(['a', 'b']));
  }
  assert.equal(resolvedRetryParents([{ id: 'c', status: 'completed', resumes_task_id: 'missing' }]).size, 0);
  assert.equal(resolvedRetryParents([{ ...tasks[0], resumes_task_id: 'a' }, { ...tasks[3], status: 'completed', resumes_task_id: 'a' }]).size, 1);
});

test('a document retry keeps its explicit link across partial snapshots, without copying stale state', () => {
  const original = { id: 'draft', status: 'failed' };
  const queued = applyResearchEvent({ ...base(), tasks: [original] },
    event(11, 'task.queued', { resumes_task_id: 'draft' }, 'revise'), 'thread-a').state;
  const running = { ...base(), cursor: 11, tasks: [original, { id: 'revise', status: 'running' }] };
  const current = mergeResearchSnapshot(running, queued);
  assert.deepEqual(current.tasks[1], { id: 'revise', status: 'running', resumes_task_id: 'draft' });
  assert.equal(resolvedRetryParents(current.tasks).size, 0);
  assert.equal('resumes_task_id' in running.tasks[1], false);
  const complete = { ...running, cursor: 14, tasks: [original, { id: 'revise', status: 'completed' }] };
  const result = mergeResearchSnapshot(complete, current);
  assert.deepEqual(resolvedRetryParents(result.tasks), new Set(['draft']));
  assert.equal(result.tasks[0].status, 'failed');
  assert.equal('resumes_task_id' in complete.tasks[1], false);
});

test('retry metadata never crosses conversations or task IDs and honors explicit snapshot values', () => {
  const failed = { id: 'draft', status: 'failed' };
  const current = { ...base(), tasks: [failed, { id: 'revise', resumes_task_id: 'draft', status: 'running' }] };
  const reply = { id: 'revise', status: 'completed' };
  const incoming = { ...base(), cursor: 14, tasks: [failed, reply] };
  for (const resumes_task_id of ['other', null, '']) {
    const explicit = { ...incoming, tasks: [failed, { ...reply, resumes_task_id }] };
    assert.equal(mergeResearchSnapshot(explicit, current).tasks[1].resumes_task_id, resumes_task_id);
  }
  const unrelated = { ...incoming, tasks: [failed, { ...reply, id: 'other' }], messages: [{ role: 'user', text: 'continue' }] };
  for (const snapshot of [unrelated, { ...incoming, thread: { id: 'thread-b' } }]) {
    const result = mergeResearchSnapshot(snapshot, current);
    assert.equal(resolvedRetryParents(result.tasks).size, 0);
    assert.equal('resumes_task_id' in result.tasks[1], false);
  }
});

test('unattached cards stay visible without a running notice after a retry stops or resolves', () => {
  const tasks = [
    { id: 'a', status: 'interrupted' },
    { id: 'b', status: 'running', resumes_task_id: 'a' },
  ];
  const cards = [{ task_id: 'b', title: 'Saved draft' }];
  const current = { ...base(), tasks };
  assert.equal(groupUnattachedMilestones(cards, tasks.at(-1))[0].live, true);
  const stopped = applyResearchEvent(current, event(11, 'task.failed', {}, 'b'), 'thread-a').state;
  for (const status of ['failed', 'interrupted', 'cancelled', 'completed', 'waiting']) {
    const retry = { id: 'c', status, resumes_task_id: 'b' };
    const snapshot = { ...base(), cursor: 12, tasks: [...stopped.tasks, retry] };
    for (const state of [stopped, mergeResearchSnapshot(snapshot, stopped)]) {
      assert.deepEqual(groupUnattachedMilestones(cards, state.tasks.at(-1)), [
        { taskId: 'b', milestones: cards, live: false },
      ]);
    }
    assert.equal(groupUnattachedMilestones(cards, { id: 'b', status })[0].live, false);
  }
});

test('only the current task can label its own saved cards as live', () => {
  const old = { task_id: 'prior' }, first = { task_id: 'new', n: 1 }, second = { task_id: 'new', n: 2 };
  const unknown = { title: 'No task recorded' };
  for (const status of ['queued', 'running']) {
    const task = { id: 'new', status };
    assert.deepEqual(groupUnattachedMilestones([old, first, unknown, second], task), [
      { taskId: 'prior', milestones: [old], live: false },
      { taskId: 'new', milestones: [first, second], live: true },
      { taskId: '', milestones: [unknown], live: false },
    ]);
    assert.equal(groupUnattachedMilestones([old], task)[0].live, false);
  }
  assert.equal(groupUnattachedMilestones([unknown])[0].live, false);
  assert.deepEqual(groupUnattachedMilestones([]), []);
});
