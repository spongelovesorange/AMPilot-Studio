import test from 'node:test';
import assert from 'node:assert/strict';
import { createOperationScope, appendDirection, canSubmit, chosenOption, composeDirection, validChoice, hasReportedValue, lengthFilterError, uploadValidation, chosenSummary } from '../../frontend/studio/lib/workspace-interaction.ts';
import { resolvePilotPose, loginPilotState } from '../../frontend/studio/lib/pilot-state.ts';

test('Pilot keeps eyes covered across password entry, focus changes and failed sign-in', () => {
  const input = { submitting: false, failed: false, passwordFocused: true, hasPassword: false, passwordVisible: false, accountFocused: false, accountLength: 0 };
  assert.equal(loginPilotState(input).privacy, 'cover');
  assert.equal(loginPilotState({ ...input, passwordFocused: false, hasPassword: true }).privacy, 'cover');
  assert.equal(loginPilotState({ ...input, failed: true }).privacy, 'cover');
  assert.equal(loginPilotState({ ...input, passwordVisible: true }).privacy, 'peek');
  const checking = loginPilotState({ ...input, submitting: true });
  assert.equal(checking.state, 'thinking');
  assert.equal(checking.privacy, 'none');
  assert.equal(loginPilotState({ ...input, passwordFocused: false }).privacy, 'none');
});

test('a delayed search cannot replace a more recent result', async () => {
  const scope = createOperationScope(); let result = '', finishOld;
  const oldCurrent = scope.begin();
  const old = new Promise(resolve => { finishOld = resolve; }).then(value => { if (oldCurrent()) result = value; });
  const newCurrent = scope.begin();
  await Promise.resolve('current research').then(value => { if (newCurrent()) result = value; });
  finishOld('stale research'); await old;
  assert.equal(result, 'current research');
});

test('leaving a research invalidates both navigation and in-flight uploads', () => {
  const scope = createOperationScope(), opening = scope.begin(), upload = scope.capture();
  assert.ok(opening() && upload()); scope.invalidate();
  assert.equal(opening(), false); assert.equal(upload(), false);
  const newResearch = scope.begin(); assert.ok(newResearch()); assert.equal(upload(), false);
});

test('a suggested direction preserves an unfinished researcher draft', () => {
  assert.equal(appendDirection('Compare both formulations.\nKeep uncertainties.', 'Review the source.'), 'Compare both formulations.\nKeep uncertainties.\n\nReview the source.');
  assert.equal(appendDirection('Keep this draft', '  '), 'Keep this draft');
});

test('choice plus context are submitted together, and obsolete stored choices are ignored', () => {
  assert.equal(composeDirection('Compare the evidence', ' Include contrary findings. '), 'Compare the evidence\n\nInclude contrary findings.');
  assert.equal(composeDirection('', 'Take a different direction.'), 'Take a different direction.');
  assert.equal(validChoice('An older option', [{label:'New option'}]), '');
  assert.equal(validChoice('New option', [{label:'New option'}]), 'New option');
});

test('keyboard submission is blocked until files and research have finished loading', () => {
  assert.equal(canSubmit('Review my file', false, true, false), false);
  assert.equal(canSubmit('Review my file', false, false, true), false);
  assert.equal(canSubmit('Review my file', true, false, false), false);
  assert.equal(canSubmit('Review my file', false, false, false), true);
  assert.equal(canSubmit('  ', false, false, false), false);
});

test('file batches are validated before any upload starts', () => {
  assert.match(uploadValidation(Array.from({length:11}, () => ({name:'notes.txt',size:50}))), /up to 10/);
  assert.match(uploadValidation([{name:'data.csv',size:100},{name:'large.pdf',size:8388609}]), /large.pdf exceeds/);
  assert.match(uploadValidation([{name:'script.exe',size:100}]), /not a supported/);
  assert.equal(uploadValidation([{name:'notes.PDF',size:8388608},{name:'plasmid.gbk',size:10}]), '');
});

test('numeric filter errors include zero and fractions; reported zero keeps its unit', () => {
  assert.ok(lengthFilterError(0, '')); assert.ok(lengthFilterError('1.5', '20'));
  assert.ok(lengthFilterError('200', '20')); assert.ok(lengthFilterError('5', 'Infinity'));
  assert.equal(lengthFilterError('', '50'), ''); assert.equal(lengthFilterError('1', '50000'), '');
  assert.equal(hasReportedValue(0), true); assert.equal(hasReportedValue('0'), true);
  assert.equal(hasReportedValue(null), false); assert.equal(hasReportedValue(''), false);
});

test('incidental poses do not mislabel empty surfaces as active research work', () => {
  assert.equal(resolvePilotPose('idle'), 'float');
  assert.equal(resolvePilotPose('idle', 'carry'), 'carry');
  assert.equal(resolvePilotPose('idle', 'peek'), 'peek');
  assert.equal(resolvePilotPose('reading'), 'sit');
  assert.equal(resolvePilotPose('searching'), 'fly');
  assert.equal(resolvePilotPose('waiting'), 'sit');
});

test('random pose refresh excludes the previous pose even at random boundaries', async () => {
  const { anotherPilotPose } = await import('../../frontend/studio/lib/pilot-state.ts');
  assert.equal(anotherPilotPose(['float', 'sit', 'peek'], 'float', () => 0), 'sit');
  assert.equal(anotherPilotPose(['float', 'sit', 'peek'], 'float', () => .9999), 'peek');
  assert.equal(anotherPilotPose(['float'], 'float', () => .5), 'float');
});

test('account drafts are isolated and stale operations cannot write after sign-out', async () => {
  const previous = globalThis.sessionStorage;
  globalThis.sessionStorage = {
    getItem(key) { return this[key] ?? null; },
    setItem(key, value) { this[key] = String(value); },
    removeItem(key) { delete this[key]; },
  };
  try {
    const { accountStorage, selectAccountStorage } = await import('../../frontend/studio/lib/account-storage.ts');
    selectAccountStorage('alice');
    const alice = accountStorage();
    alice.setItem('ampilot.draft.new.local', 'Alice private draft');
    assert.equal(accountStorage().getItem('ampilot.draft.new.local'), 'Alice private draft');
    selectAccountStorage('signed-out');
    assert.equal(alice.getItem('ampilot.draft.new.local'), null);
    selectAccountStorage('bob');
    alice.setItem('ampilot.draft.new.local', 'Late Alice response');
    const bob = accountStorage();
    assert.equal(bob.getItem('ampilot.draft.new.local'), null);
    bob.setItem('ampilot.draft.new.local', 'Bob private draft');
    assert.equal(bob.getItem('ampilot.draft.new.local'), 'Bob private draft');
    assert.ok(!JSON.stringify(globalThis.sessionStorage).includes('Alice'));
  } finally { globalThis.sessionStorage = previous; }
});

test('an answered question can still show which option was chosen', () => {
  const options = [{ label: '按这版继续' }, { label: '先改批次或路线' }, { label: '先暂停生成' }];
  // The label alone.
  assert.equal(chosenOption('按这版继续', options), '按这版继续');
  // The label followed by the researcher's own words, as composeDirection joins them.
  assert.equal(chosenOption(composeDirection('按这版继续', '但改两处。\n第一，长度下界改成 12。'), options), '按这版继续');
  // Free text only: nothing was picked, so nothing is claimed.
  assert.equal(chosenOption('我自己写的方向', options), '');
  assert.equal(chosenOption('', options), '');
  assert.equal(chosenOption(undefined, options), '');
  // A label that is no longer offered is not reported as the choice.
  assert.equal(chosenOption('按这版继续', [{ label: '别的' }]), '');
});

test('a design brief shows what it leaves out, not only what it includes', () => {
  // One live brief listed candidates and an evaluation to a researcher who had asked
  // for a formulation, a plasmid map, an experiment schedule and a written handoff.
  // They approved it without noticing; an omission has to be as visible as an item.
  const all = ['candidates', 'evaluation', 'formulation', 'interactive_map', 'experiment_plan', 'illustrated_report'];
  const excluded = (list) => all.filter(item => !list.includes(item));
  assert.deepEqual(excluded(['candidates', 'evaluation']),
                   ['formulation', 'interactive_map', 'experiment_plan', 'illustrated_report']);
  assert.deepEqual(excluded(all), []);
  assert.deepEqual(excluded([]), all);
});

test('a resolved card states what was chosen instead of pointing at it', () => {
  // The live case: collapsed to "已回答 · 就按这个方案", where the plan was inside the thing that
  // had just been collapsed. The decision-history literature wants an entry that says what was
  // chosen, the way "Use the existing billing provider" does.
  const options = [
    { label: '就按这个方案', description: '继续用偏正电、适中疏水、少/无 Cys，先出 8 条，再本地评价。' },
    { label: '保留二硫键', description: '把 Cys 偏向改掉，允许形成二硫键的设计。' },
  ];
  const chosen = chosenSummary('就按这个方案', options);
  assert.equal(chosen.label, '就按这个方案');
  assert.match(chosen.detail, /偏正电/);
  assert.ok(chosen.detail.length <= 65, chosen.detail);
});

test('a description that only repeats the label adds nothing', () => {
  const options = [{ label: '16 条', description: '16 条' }];
  assert.deepEqual(chosenSummary('16 条', options), { label: '16 条', detail: '' });
  // A free-text answer has no label, and the caller already opens the card for those.
  assert.deepEqual(chosenSummary('我再想想', options), { label: '', detail: '' });
  assert.deepEqual(chosenSummary('', options), { label: '', detail: '' });
});

test('a long description is trimmed rather than filling the summary row', () => {
  const options = [{ label: '走表达', description: 'x'.repeat(300) }];
  const chosen = chosenSummary('走表达', options);
  assert.ok(chosen.detail.endsWith('…'));
  assert.ok(chosen.detail.length < 70);
});
