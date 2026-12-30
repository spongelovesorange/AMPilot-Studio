import test from 'node:test';
import assert from 'node:assert/strict';
import { hc50ModelNote, attributedModel, messageAttribution } from '../../frontend/studio/lib/model-attribution.ts';

// The display names App.vue holds; the library takes them as a function so the map stays
// with the interface and the rule stays testable.
const NAMES = { 'gpt-5.4-mini': 'GPT-5.4 mini', 'claude-haiku-5-5': 'Claude Haiku 5.5',
                'claude-sonnet-5-5': 'Claude Sonnet 5.5' };
const name = (id) => NAMES[id] || id;

// -0.0253 is the external HemoPI2 model's held-out R-squared, recorded in
// backend/amp/data/model_cards/hc50_hemopi2_external.json. This repository's own HC50
// baseline reaches +0.193 on its own split, which that card states beside it.
const HEMOPI2 = { model_name: 'hemopi2_hc50_external', held_out_r2: -0.0253 };

test('the sentence names the model whose number it is quoting', () => {
  const note = hc50ModelNote(HEMOPI2);
  assert.ok(note.includes('hemopi2_hc50_external'), note);
  assert.ok(note.includes('-0.0253'), note);
});

test('a negative R-squared is never attributed to the local baseline by default', () => {
  // The card read "The HC50 baseline's held-out R² is -0.0253" whichever model answered,
  // so one model's failure was printed under another model's name, on the row a reader
  // uses to decide whether a peptide is safe enough to carry forward.
  // Checking for the exact old sentence would pass again the moment someone reworded it,
  // so the invariant is the one that matters: when a model is named, no other model's
  // name -- or a stand-in standing for one -- appears in the sentence.
  const note = hc50ModelNote(HEMOPI2);
  assert.ok(!/baseline/i.test(note), `names a model it did not come from: ${note}`);
  assert.ok(!/基线/.test(hc50ModelNote(HEMOPI2, true)), hc50ModelNote(HEMOPI2, true));
});

test('the Chinese card names it too', () => {
  const note = hc50ModelNote(HEMOPI2, true);
  assert.ok(note.includes('hemopi2_hc50_external'), note);
  assert.ok(note.includes('不能用来给安全性排序'), note);
});

test('an unnamed model gets a stand-in that does not claim to be a particular one', () => {
  assert.equal(attributedModel({ held_out_r2: -0.1 }), 'the HC50 model');
  assert.equal(attributedModel({ held_out_r2: -0.1 }, true), 'HC50 模型');
  assert.ok(!attributedModel({ held_out_r2: -0.1 }).includes('baseline'));
});

test('a usable R-squared does not get the cannot-rank sentence', () => {
  const note = hc50ModelNote({ model_name: 'hc50_regressor', held_out_r2: 0.193 });
  assert.ok(!note.includes('cannot rank safety'), note);
});

test('missing quality never throws and never invents a number', () => {
  for (const q of [null, undefined, {}, { model_name: 'x' }]) {
    const note = hc50ModelNote(q);
    assert.ok(typeof note === 'string');
    assert.ok(!note.includes('undefined') && !note.includes('NaN'), note);
  }
});

// --- The label under a reply names the model that wrote it -----------------------

test('a turn answered by a different model than it asked for names the answerer', () => {
  // Measured on a live dev turn: requested gpt-5.4-mini, whose upstream pool was full,
  // answered by claude-haiku-5-5. The label read "GPT-5.4 mini".
  const got = messageAttribution({ model: 'gpt-5.4-mini', answered_by: 'claude-haiku-5-5' }, name);
  assert.equal(got.label, 'Claude Haiku 5.5');
  assert.ok(!got.label.includes('GPT'), got.label);
  assert.ok(got.title.includes('GPT-5.4 mini'), got.title);
});

test('the ordinary turn says just its model, with nothing to explain', () => {
  const got = messageAttribution({ model: 'claude-sonnet-5-5', answered_by: 'claude-sonnet-5-5' }, name);
  assert.equal(got.label, 'Claude Sonnet 5.5');
  assert.equal(got.title, '');
});

test('a turn that switched model part-way does not report the last one as the only one', () => {
  const got = messageAttribution({ model: 'gpt-5.4-mini', answered_by: 'gpt-5.4-mini,claude-haiku-5-5' }, name);
  assert.ok(got.label.startsWith('Claude Haiku 5.5'), got.label);
  assert.ok(/switched/.test(got.label), got.label);
  assert.ok(got.title.includes('GPT-5.4 mini') && got.title.includes('Claude Haiku 5.5'), got.title);
  // The request was honoured for part of the turn, so there is no full queue to report.
  assert.ok(!/queue was full/.test(got.title), got.title);
});

test('a turn with nothing answered yet shows the request and claims no authorship', () => {
  const got = messageAttribution({ model: 'claude-sonnet-5-5', answered_by: '' }, name);
  assert.equal(got.label, 'Claude Sonnet 5.5');
  assert.equal(got.title, '');
  assert.equal(messageAttribution({ model: '', answered_by: '' }, name), null);
  assert.equal(messageAttribution(undefined, name), null);
});

test('the Chinese label explains the switch in Chinese', () => {
  const got = messageAttribution({ model: 'gpt-5.4-mini', answered_by: 'claude-haiku-5-5' }, name, true);
  assert.ok(got.title.includes('实际回答的是 Claude Haiku 5.5'), got.title);
  assert.ok(!got.title.includes('队列'), 'The author field does not establish why a historical turn switched');
  assert.ok(!/was requested/.test(got.title), got.title);
});
