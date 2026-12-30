import test from 'node:test';
import assert from 'node:assert/strict';
import { visibleAssayConditions, deferredAssayCount, assayCardHeadline } from '../../frontend/studio/lib/assay-disclosure.ts';

const EIGHT = [
  { key: 'disk_diffusion', decisive: true }, { key: 'medium', decisive: true },
  { key: 'endpoint', decisive: false }, { key: 'bicarbonate', decisive: false },
  { key: 'inoculum', decisive: false }, { key: 'labware', decisive: true },
  { key: 'salt', decisive: false }, { key: 'ph', decisive: false },
];

test('only the rows that decide whether the number means anything are shown first', () => {
  const shown = visibleAssayConditions(EIGHT);
  assert.deepEqual(shown.map(r => r.key), ['disk_diffusion', 'medium', 'labware']);
  assert.equal(deferredAssayCount(EIGHT), 5);
});

test('nothing is dropped, only deferred', () => {
  assert.equal(visibleAssayConditions(EIGHT, true).length, 8);
  assert.equal(deferredAssayCount(EIGHT, true), 0);
});

test('a card saved before rows carried the flag still shows all of them', () => {
  // Showing nothing would be worse than showing eight.
  const old = EIGHT.map(({ key }) => ({ key }));
  assert.equal(visibleAssayConditions(old).length, 8);
  assert.equal(deferredAssayCount(old), 0);
});

test('an empty or missing list never throws', () => {
  assert.deepEqual(visibleAssayConditions([]), []);
  assert.deepEqual(visibleAssayConditions(undefined), []);
  assert.equal(deferredAssayCount(undefined), 0);
});

test('the card headline counts the rows it is showing, not all of them', () => {
  // The saved sentence counts eight because the report prints eight. The card shows the decisive
  // three, and it read "常规药敏测试有 8 处..." above three rows, so the number a reader checked
  // against what they could see did not match.
  const card = {
    headline_zh: '常规药敏测试有 8 处会让阳离子肽得到错误的数。',
    headline_en: '8 places in routine susceptibility testing give a cationic peptide the wrong number.',
    conditions: [
      { key: 'disk_diffusion', decisive: true }, { key: 'medium', decisive: true },
      { key: 'labware', decisive: true }, { key: 'inoculum' }, { key: 'reading' },
      { key: 'salt' }, { key: 'serum' }, { key: 'replicates' },
    ],
  };
  const collapsed = assayCardHeadline(card, true, false);
  assert.match(collapsed, /这 3 处/);
  assert.ok(!collapsed.includes('8 处'), collapsed);
  // Expanded, every row is visible and the saved sentence is right again.
  assert.equal(assayCardHeadline(card, true, true), card.headline_zh);
  assert.match(assayCardHeadline(card, false, false), /^3 places/);
});

test('a card with nothing deferred keeps its saved headline', () => {
  const card = { headline_zh: '两处会让数偏掉。', conditions: [{ key: 'a' }, { key: 'b' }] };
  assert.equal(assayCardHeadline(card, true, false), card.headline_zh);
  assert.equal(assayCardHeadline({ conditions: [] }, true, false), '');
});
