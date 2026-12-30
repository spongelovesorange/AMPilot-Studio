import test from 'node:test';
import assert from 'node:assert/strict';
import { findAnalyses } from '../../frontend/studio/lib/research-materials.ts';

const items = [
  { id: 'review', kind: 'formulation', title: 'Carrier evidence', summary: 'Salt conditions need checking', updated: '2026-09-12' },
  { id: 'evaluation', kind: 'evaluation', title: 'Batch A', candidate_ids: ['AMP-0042'], updated: '2026-09-13' },
  { id: 'figure', kind: 'figure', title: 'Carrier evidence figure', updated: '2026-09-14' },
  { id: 'legacy', kind: 'legacy_review', title: 'Earlier review' },
];

test('library excludes figure duplicates, retains older kinds and leaves the source order intact', () => {
  const before = structuredClone(items);
  assert.deepEqual(findAnalyses(items).map(i => i.id), ['evaluation', 'review', 'legacy']);
  assert.deepEqual(items, before);
});

test('candidate identities and readable type names are searchable, without inferred associations', () => {
  assert.deepEqual(findAnalyses(items, '  candidate   amp-0042  ').map(i => i.id), ['evaluation']);
  assert.deepEqual(findAnalyses(items, 'amp-0042', 'formulation'), []);
  assert.deepEqual(findAnalyses(items, 'carrier salt').map(i => i.id), ['review']);
  assert.deepEqual(findAnalyses(items, 'amp-0043'), []);
});

test('clearing filters restores every saved analysis, including records without timestamps', () => {
  assert.equal(findAnalyses(items, 'missing', 'evaluation').length, 0);
  assert.deepEqual(findAnalyses(items, '', 'legacy_review').map(i => i.id), ['legacy']);
  assert.equal(findAnalyses(items, '  ', '').length, 3);
});
