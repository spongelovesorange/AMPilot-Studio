import { test } from 'node:test';
import assert from 'node:assert/strict';
import { candidateSequences, planRequest, readyToPlan } from '../../frontend/studio/lib/measurement-plan.ts';

const form = (overrides = {}) => ({
  organism: ' Staphylococcus aureus ',
  candidateText: 'KRWWKWWRRWKK\nflpiigkllsgll',
  readings: [{ sequence: 'GLFDIIKKIAESF', value_um: 16, qualifier: '=' }],
  decision: 'threshold', thresholdUm: 8, budget: 2, ...overrides,
});

test('a sequence typed in lower case is the same peptide', () => {
  assert.deepEqual(candidateSequences('krwwkwwrrwkk'), ['KRWWKWWRRWKK']);
});

test('blank lines, commas and repeats do not become candidates', () => {
  assert.deepEqual(candidateSequences('AAA,\n\n BBB ;AAA\n'), ['AAA', 'BBB']);
  assert.deepEqual(candidateSequences('   '), []);
});

test('a half-filled reading row is not sent as a measurement', () => {
  const request = planRequest(form({
    readings: [
      { sequence: 'GLFDIIKKIAESF', value_um: 16, qualifier: '=' },
      { sequence: '', value_um: 32, qualifier: '=' },      // the researcher started a row
      { sequence: 'RWRWRWRWRW', value_um: null, qualifier: '>' },  // and did not finish it
      { sequence: 'KKKK', value_um: 0, qualifier: '=' },    // zero is not a concentration
    ],
  }));
  assert.equal(request.reference_measurements.length, 1);
  assert.equal(request.reference_measurements[0].sequence, 'GLFDIIKKIAESF');
});

test('a bound keeps its qualifier all the way to the request', () => {
  const request = planRequest(form({
    readings: [{ sequence: 'rwrwrwrwrw', value_um: 64, qualifier: '>' }],
  }));
  assert.deepEqual(request.reference_measurements[0],
    { sequence: 'RWRWRWRWRW', organism: 'Staphylococcus aureus', qualifier: '>', value_um: 64 });
});

test('a qualifier the endpoint does not take never leaves the panel', () => {
  const request = planRequest(form({
    readings: [{ sequence: 'AAAA', value_um: 4, qualifier: '≈' }],
  }));
  assert.equal(request.reference_measurements[0].qualifier, '=');
});

test('the organism is trimmed and carried onto every row', () => {
  const request = planRequest(form());
  assert.equal(request.candidates[0].organism, 'Staphylococcus aureus');
  assert.equal(request.reference_measurements[0].organism, 'Staphylococcus aureus');
  assert.deepEqual(request.candidates.map(c => c.sequence), ['KRWWKWWRRWKK', 'FLPIIGKLLSGLL']);
});

test('the budget stays inside what the endpoint accepts', () => {
  assert.equal(planRequest(form({ budget: 99 })).budget, 10);
  assert.equal(planRequest(form({ budget: -3 })).budget, 0);
  assert.equal(planRequest(form({ budget: 2.7 })).budget, 2);
  assert.equal(planRequest(form({ budget: NaN })).budget, 0);
});

test('a threshold that is not a concentration falls back rather than being sent', () => {
  assert.equal(planRequest(form({ thresholdUm: 0 })).threshold_um, 8);
  assert.equal(planRequest(form({ thresholdUm: 32 })).threshold_um, 32);
});

test('the form is not ready without a candidate or without an organism', () => {
  assert.equal(readyToPlan(form()), true);
  assert.equal(readyToPlan(form({ candidateText: '  ' })), false);
  assert.equal(readyToPlan(form({ organism: '' })), false);
});


test('experimental acquisition is an explicit choice, never the default', () => {
  assert.equal(planRequest(form()).selection_policy, 'greedy_mean');
  assert.equal(planRequest(form({ selectionPolicy: 'target_contrast_weighted' })).selection_policy, 'target_contrast_weighted');
});

test('a started reading must be completed or removed before the user can plan', () => {
  assert.equal(readyToPlan(form({ readings: [{ sequence: '', value_um: null, qualifier: '=' }] })), true);
  for (const reading of [
    { sequence: 'GLFDIIKKIAESF', value_um: null, qualifier: '=' },
    { sequence: '', value_um: 16, qualifier: '=' },
    { sequence: 'GLFDIIKKIAESF', value_um: 0, qualifier: '=' },
    { sequence: 'GLFDIIKKIAESF', value_um: Infinity, qualifier: '=' },
  ]) assert.equal(readyToPlan(form({ readings: [reading] })), false);
});

test('invalid residue codes, labels and oversized candidate sets are caught before a request', () => {
  for (const candidateText of ['AMP-001', 'KRWWZZ', '>name\nKRWWKWWRRWKK', 'A'.repeat(201), Array.from({length:51}, (_,i) => 'A'.repeat(i+1)).join('\n')]) {
    assert.equal(readyToPlan(form({ candidateText })), false, candidateText);
  }
  assert.equal(readyToPlan(form({ candidateText: 'krwwkwwrrwkk' })), true);
});

test('invalid scenario numbers do not silently become defaults in the interactive form', () => {
  for (const thresholdUm of [0, -1, Infinity, NaN, '']) assert.equal(readyToPlan(form({ thresholdUm })), false);
  for (const budget of [-1, 11, 1.5, Infinity, NaN, '']) assert.equal(readyToPlan(form({ budget })), false);
  assert.equal(readyToPlan(form({ budget:0 })), true);
  assert.equal(readyToPlan(form({ decision:'ranking', thresholdUm:'' })), true);
});
