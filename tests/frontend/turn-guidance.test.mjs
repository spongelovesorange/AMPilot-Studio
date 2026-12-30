import assert from 'node:assert/strict';
import test from 'node:test';
import { displayedReply, progressSummary, turnGuidance, needsClarification } from '../../frontend/studio/lib/turn-guidance.ts';
import { cardContext } from '../../frontend/studio/lib/assay-disclosure.ts';

function documentReview() {
  return {
    plan: { required_outputs: ['evaluation'] },
    tasks: [{ id: 'edit', status: 'completed' }],
    next_step: { key: 'font', needs_the_researcher: true },
    pipeline: ['audience','goal','outline','sections','spelling','font','headers','footnotes',
      'captions','margins','preview','draft'].map(key => ({ key, done: !['font','captions','margins'].includes(key) })),
  };
}

test('a later saved draft leaves all three earlier gaps open without changing the underlying records', () => {
  const state = documentReview();
  const copy = structuredClone(state);
  const guide = turnGuidance(state);
  assert.equal(guide.kind, 'review');
  assert.equal(guide.finished, 9);
  assert.equal(guide.applicable.length, 12);
  assert.deepEqual([...guide.gaps], ['font', 'captions', 'margins']);
  assert.deepEqual(guide.open.map(row => row.key), [...guide.gaps]);
  assert.equal(guide.next.key, 'font');
  assert.deepEqual(state, copy);
});

test('inapplicable steps do not count and an unfinished tail is not an earlier gap', () => {
  const state = documentReview();
  state.pipeline[5].applicable = false;
  state.pipeline[10].done = state.pipeline[11].done = false;
  const summary = progressSummary(state);
  assert.equal(summary.applicable.length, 11);
  assert.equal(summary.gaps.size, 0);
  assert.equal(summary.next.key, 'captions');
  assert.equal(turnGuidance(state).waiting, false);
  state.pipeline.forEach(row => {row.done = false;});
  assert.equal(progressSummary(state).gaps.size, 0);
  assert.equal(turnGuidance({...state, next_step:null}), null);
});

test('use the current real question when present, even without a standalone answer message', () => {
  const state = documentReview();
  state.questions = [{id:'old', status:'pending'}, {id:'current', task_id:'edit', status:'pending'}];
  state.tasks[0].status = 'waiting';
  assert.deepEqual(turnGuidance(state), {kind:'question', id:'current'});
  assert.equal(needsClarification('继续', turnGuidance(state)), true);
  state.questions.forEach(q => {q.status='answered';});
  assert.equal(turnGuidance(state).kind, 'review');
  state.proposals = [{status:'pending'}];
  assert.equal(turnGuidance(state), null);
});

test('no competing guide during Retry, interruption, loading, greeting or after completion', () => {
  const state = documentReview();
  for (const status of ['queued','running','failed','interrupted','cancelled']) {
    assert.equal(turnGuidance({...state, tasks:[{status}]}), null);
  }
  assert.equal(turnGuidance(state,true), null);
  assert.equal(turnGuidance({...state, plan:{}}), null);
  assert.equal(turnGuidance({...state, tasks:[]}), null);
  state.pipeline.forEach(step => {step.done = true;});
  assert.equal(turnGuidance(state), null);
});

test('clarify bare navigation only when ambiguous, including after a refresh with no next_step', () => {
  const state = documentReview();
  delete state.next_step;
  const guide = turnGuidance(state);
  for (const text of [' CONTINUE. ', '继续。', 'Go on!', '下一步']) assert.ok(needsClarification(text, guide));
  for (const text of ['Continue with my draft', '继续编辑标题', 'do not continue', 'Next page']) assert.ok(!needsClarification(text, guide));
  state.pipeline.forEach(row => {row.done = row.key !== 'draft';});
  assert.ok(!needsClarification('continue', turnGuidance(state)));
  state.next_step = {key:'draft',needs_the_researcher:true};
  assert.ok(needsClarification('continue', turnGuidance(state)));
  assert.ok(!needsClarification('continue', null));
});

test('card context never asserts consent based on the presence of a saved record', () => {
  const card = Object.freeze({
    provenance_en: 'Saved context. You have a chosen candidate and a settled route, so for the next numbers to mean anything these have to change first.',
    provenance_zh: '已保存。现在你已经选定候选、也定了做法，接下来测出来的数要算数，就得先把下面这几条改掉。',
  });
  assert.equal(cardContext(card, false), 'Saved context.');
  assert.equal(cardContext(card, true), '已保存。');
  assert.equal(cardContext({provenance_en:'A decision was recorded.'}, false), 'A decision was recorded.');
});

test('deferred records keep the original three topics visible without claiming final completion', () => {
  const state = documentReview();
  for (const row of state.pipeline.slice(-2)) {
    Object.assign(row, { done: false, recorded: true, blocked_reason: 'earlier_steps' });
  }
  const summary = progressSummary(state);
  assert.equal(summary.finished, 7);
  assert.equal(summary.open.length, 5);
  assert.deepEqual([...summary.gaps], ['font', 'captions', 'margins']);
  assert.deepEqual(turnGuidance(state).open.map(row => row.key), [...summary.gaps]);
});

test('discussion response keeps the current topic, even outside an active project', () => {
  const state = {tasks:[{id:'a',status:'completed'}], messages:[{id:'m',task_id:'a',role:'assistant'}],
    reply_prompt:{task_id:'a',message_id:'m',topic:'Font',question:''}};
  assert.equal(turnGuidance(state).reply.topic, 'Font');
  assert.ok(needsClarification('continue', turnGuidance(state)));
  assert.equal(turnGuidance({...state, reply_prompt:{...state.reply_prompt,task_id:'old'}}), null);
  assert.equal(turnGuidance({...state, messages:[{id:'later',task_id:'a',role:'assistant'}]}), null);
  assert.equal(turnGuidance({...state, questions:[{id:'card',task_id:'a',status:'pending'}]}).kind,'question');
  assert.equal(turnGuidance({...state,proposals:[{status:'pending'}]}),null);
  assert.equal(turnGuidance({...state,tasks:[{id:'a',status:'failed'}]}), null);
});

test('only a verified navigation suffix on the exact message is suppressed', () => {
  const msg = { id:'m', task_id:'t', text:'Do you have a draft?\n\nNext is editing.' };
  const prompt = { message_id:'m', task_id:'t', automatic_footer:'\n\nNext is editing.' };
  assert.equal(displayedReply(msg, prompt), 'Do you have a draft?');
  assert.equal(displayedReply(msg, {...prompt, task_id:'earlier'}), msg.text);
  assert.equal(displayedReply(msg, {...prompt, automatic_footer:'a draft?'}), msg.text);
  assert.equal(displayedReply(msg), 'Do you have a draft?\n\nNext is editing.');
});

test('explicit choices and notes belong to the latest message and survive a rerender', () => {
  const state = documentReview();
  state.messages = [{ id: 'a', role: 'assistant', task_id: 'edit' }];
  const options = [{ label: 'Serif', description: 'Print' }, { label: 'Sans', description: 'Screen' }];
  state.reply_prompt = { task_id: 'edit', message_id: 'a', question: 'Which font do you prefer?', options };
  let guide = turnGuidance(state);
  assert.equal(guide.reply.messageId, 'a');
  assert.deepEqual(guide.reply.options, options);
  assert.equal(guide.waiting, true);
  state.reply_prompt.previous = { choice: 'Serif', response: 'Serif\n\nHeadings only.' };
  guide = turnGuidance(state);
  assert.equal(guide.waiting, false);
  assert.equal(guide.reply.previous.response, 'Serif\n\nHeadings only.');
  state.questions = [{ status: 'pending', task_id: 'edit', id: 'native' }];
  assert.deepEqual(turnGuidance(state), { kind: 'question', id: 'native' });
});

test('do not suggest the answered topic again or falsely advance progress', () => {
  const state = documentReview();
  state.pipeline[5].name_en = 'Font';
  state.discussion_replies = [{ topic: 'Font', choice: 'Serif' }];
  const guide = turnGuidance(state);
  assert.equal(guide.next.key, 'captions');
  assert.equal(guide.waiting, false);
  assert.deepEqual(guide.open.map(row => row.key), ['captions', 'margins']);
  assert.equal(progressSummary(state).open.length, 3);
  assert.equal(progressSummary(state).finished, 9);
});

test('card delivery diagnostics only attach to the published reply and contain no raw input in copies', async () => {
  const { cardDiagnostic } = await import('../../frontend/studio/lib/turn-guidance.ts');
  const issues = [{ question: 'Which font?', code: 'clarification_limit' },
    { question: 'Which spacing?', code: 'option_too_long', option: 2, size: 407, limit: 360, error: 'private' }];
  const state = { tasks: [{id:'t',status:'completed'}], messages:[{role:'assistant',task_id:'t',id:'m'}],
    reply_prompt:{message_id:'m',task_id:'t',delivery_issues:issues} };
  assert.deepEqual(turnGuidance(state).reply.issues, issues);
  assert.equal(turnGuidance(state).reply.options.length, 0);
  assert.equal(cardDiagnostic(issues), 'AMPilot · question display\nclarification_limit\noption_too_long option=2 length=407 limit=360');
  assert.equal(cardDiagnostic([{ code: 'secret' }]), 'AMPilot · question display\ncard_unavailable');
  assert.equal(turnGuidance({ ...state, tasks: [{id:'newer',status:'completed'}] }), null);
  assert.equal(turnGuidance({ ...state, questions: [{id:'other',task_id:'t', status:'pending'}] }).kind, 'question');
});
