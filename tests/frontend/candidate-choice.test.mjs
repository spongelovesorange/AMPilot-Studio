import { test } from 'node:test';
import assert from 'node:assert/strict';
import { asksWhichCandidates, theCardAShortlistAnswers } from '../../frontend/studio/lib/candidate-choice.ts';

const card = (over = {}) => ({
  id: 'q1', task_id: 'task_1', status: 'pending',
  payload: { options: [{ label: '化学合成' }, { label: '重组表达（E. coli）' },
                       { label: '先不定，两条都留着' }] },
  ...over,
});

const candidateCard = (over = {}) => card({
  id: 'q_shortlist',
  payload: { options: [
    { label: '013 + 012', description: 'AMP-7e86dc-013、AMP-7e86dc-012 往下走' },
    { label: '只要 013', description: 'AMP-7e86dc-013 单独推进' },
  ] },
  ...over,
});

test('the route card is not a channel for a shortlist', () => {
  // The reported incident: 就用这几条继续：AMP-7e86dc-013。其余的先不做。 was submitted as the
  // answer to 这几条的生产路线走化学合成还是重组表达？ and the researcher was defaulted into 化学合成.
  assert.equal(asksWhichCandidates(card()), false);
  assert.equal(theCardAShortlistAnswers([card()], 'task_1'), undefined);
});

test('a card that names candidate IDs in its own options is the channel', () => {
  assert.equal(asksWhichCandidates(candidateCard()), true);
  assert.equal(theCardAShortlistAnswers([candidateCard()], 'task_1').id, 'q_shortlist');
});

test('it picks the candidate card even when another card is open beside it', () => {
  const found = theCardAShortlistAnswers([card(), candidateCard()], 'task_1');
  assert.equal(found.id, 'q_shortlist');
});

test('an answered card is not a channel', () => {
  assert.equal(theCardAShortlistAnswers([candidateCard({ status: 'answered' })], 'task_1'), undefined);
});

test('a card belonging to an earlier turn is not a channel', () => {
  assert.equal(theCardAShortlistAnswers([candidateCard({ task_id: 'task_0' })], 'task_1'), undefined);
});

test('with no card at all the choice goes to the composer', () => {
  assert.equal(theCardAShortlistAnswers([], 'task_1'), undefined);
  assert.equal(theCardAShortlistAnswers(null, 'task_1'), undefined);
  assert.equal(theCardAShortlistAnswers([candidateCard()], undefined), undefined);
});

test('an id-shaped string that is not a candidate id does not make it a candidate card', () => {
  const near = card({ payload: { options: [{ label: 'AMP-7e86dc' }, { label: 'AMP-XXXXXX-013' }] } });
  assert.equal(asksWhichCandidates(near), false);
});

test('a malformed card does not throw', () => {
  for (const bad of [null, undefined, {}, { payload: null }, { payload: { options: 'nope' } }]) {
    assert.equal(asksWhichCandidates(bad), false);
  }
});
