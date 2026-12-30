import { test } from 'node:test';
import assert from 'node:assert/strict';
import { activitySummary } from '../../frontend/studio/lib/activity-summary.ts';

const group = (kind, name, n = 1, data = {}) => ({
  kind, name, key: name + kind,
  events: Array.from({ length: n }, (_, i) => ({ seq: i, data: { name, ...data } })),
});

test('a call that failed does not count towards the work it did not do', () => {
  const line = activitySummary([
    group('tool.completed', 'search_papers_online', 2),
    group('tool.failed', 'search_papers_online', 3, { guidance: false }),
  ], false);
  assert.match(line, /2/);
  assert.doesNotMatch(line, /5/, 'the three failures were being counted as searches');
});

test('a step that broke is named in the summary, the way the references do it', () => {
  const line = activitySummary([
    group('tool.completed', 'search_papers_online', 2),
    group('tool.failed', 'search_papers_online', 1, { guidance: false }),
  ], false);
  assert.match(line, /\(1 failed\)/);
});

test('a guard redirecting the agent is not a failure to report', () => {
  const line = activitySummary([
    group('tool.completed', 'search_papers_online', 2),
    group('tool.failed', 'ask_researcher', 4, { guidance: true }),
  ], false);
  assert.doesNotMatch(line, /failed/);
});

test('an event recorded before the flag existed is not counted either way', () => {
  const line = activitySummary([
    group('tool.completed', 'search_papers_online', 2),
    group('tool.failed', 'ask_researcher', 2),
  ], false);
  assert.doesNotMatch(line, /failed/);
});

test('the Chinese line says it in Chinese', () => {
  const line = activitySummary([
    group('tool.completed', 'search_papers_online', 2),
    group('tool.failed', 'search_papers_online', 2, { guidance: false }),
  ], true);
  assert.match(line, /2 处未成功/);
});

test('a turn summary cannot inherit a previous turns document save', async () => {
  const { activityForTask } = await import('../../frontend/studio/lib/activity-summary.ts');
  const groups = [
    {kind:'tool.completed', name:'update_document', events:[{task_id:'previous'}]},
    {kind:'tool.completed', name:'read_document', events:[{task_id:'previous'}, {task_id:'current'}]},
  ];
  assert.equal(activitySummary(activityForTask(groups, 'current'), false), 'read 1 saved record');
  assert.equal(activitySummary(activityForTask(groups, 'ordinary-chat'), false), '');
  assert.equal(activitySummary(activityForTask(groups, undefined), false), '');
});

test('evaluating or screening an existing batch does not claim generation', () => {
  assert.equal(activitySummary([group('tool.completed','evaluate_candidates')],false),'evaluated candidates');
  assert.equal(activitySummary([group('tool.completed','screen_candidates')],false),'screened candidates');
  assert.equal(activitySummary([group('tool.completed','read_document')],false),'read 1 saved record');
  assert.equal(activitySummary([group('tool.completed','read_research_item')],true),'查看了 1 条已保存记录');
});
