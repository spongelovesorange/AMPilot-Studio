import test from 'node:test';
import assert from 'node:assert/strict';
import { checkedAnnotations, coordinateLabel, selectionLabel, strandLabel } from '../../frontend/studio/lib/sequence-coordinates.ts';

const packet = () => ({ sequence: 'ACGTACGTACGT', record: { length_bp: 12, features: [{ id: 'feature-1', segments: [{ start_bp: 0, end_bp: 3, strand: 1, coordinate_status: 'exact' }, { start_bp: 9, end_bp: 12, strand: -1, coordinate_status: 'exact' }] }] }, annotations: [{ feature_id: 'feature-1', segment_index: 0, name: 'First', start: 0, end: 3, direction: 1 }, { feature_id: 'feature-1', segment_index: 1, name: 'Last', start: 9, end: 12, direction: -1 }] });

test('first/last bases and reverse joined segments retain exact coordinates', () => {
  const data = packet(); const original = JSON.stringify(data); const rows = checkedAnnotations(data);
  assert.deepEqual(rows.map(r => [r.start, r.end, r.direction]), [[0, 3, 1], [9, 12, -1]]);
  assert.equal(rows[1].id, 'ampilot-feature-1-part-1');
  assert.equal(coordinateLabel(0, 3), '1–3 bp'); assert.equal(coordinateLabel(9, 12), '10–12 bp');
  assert.equal(JSON.stringify(data), original);
});

test('invalid geometry is rejected instead of normalized or guessed', () => {
  for (const edit of [d => d.annotations[0].start = -1, d => d.annotations[0].end = 13, d => d.annotations[0].end = 2, d => d.annotations[1].direction = 1, d => d.record.length_bp = 13, d => d.record.features[0].segments[0].coordinate_status = 'fuzzy', d => d.record.features[0].segments[0].external_reference = 'OTHER']) {
    const data = packet(); edit(data); assert.throws(() => checkedAnnotations(data));
  }
});

test('unknown strand stays unknown without a forward arrow', () => {
  const data = packet(); data.annotations[0].direction = 0; data.record.features[0].segments[0].strand = null;
  assert.equal(checkedAnnotations(data)[0].direction, 0); assert.equal(strandLabel(null), 'Direction unspecified');
});

test('reverse linear drags and circular origin crossings are different selections', () => {
  assert.equal(selectionLabel({ start: 8, end: 3, viewer: 'LINEAR' }, 12), '4–8 bp · 5 bases');
  assert.equal(selectionLabel({ start: 8, end: 3, clockwise: true, viewer: 'CIRCULAR' }, 12), '9–12 bp + 1–3 bp · crosses the origin');
  assert.equal(selectionLabel({ start: 8, end: 3, clockwise: false, viewer: 'CIRCULAR' }, 12), '4–8 bp · 5 bases');
  assert.equal(selectionLabel({ start: 3, end: 8, clockwise: false, viewer: 'CIRCULAR' }, 12), '9–12 bp + 1–3 bp · crosses the origin');
  assert.equal(selectionLabel({ start: 0, end: 0 }, 12), '');
});
