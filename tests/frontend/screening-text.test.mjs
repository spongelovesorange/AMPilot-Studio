import { test } from 'node:test';
import assert from 'node:assert/strict';
import { screeningClaim } from '../../frontend/studio/lib/screening-text.ts';

const models = 'hc50_random_forest_baseline、mic_gram_negative_random_forest_baseline';
const stats = 'held-out rank correlation 0.4335；held-out rank correlation 0.5108';
const tail = '这不等于它们低溶血。这些模型能给批内排序，证明不了任何一条在小鼠身上安全。';
const saved = Object.freeze({criterion:'min_selectivity_index', is_a_safety_requirement:true,
  means:`清过这条线，说明在 ${models}（${stats}）给出的排序里，它们排在你画的线之上。${tail}`,
  what_would_establish_it: Object.freeze(['实测溶血（RBC）实验'])});

test('the reported Chinese screen keeps both model names and statistics in English', () => {
  const before = JSON.stringify(saved);
  const translated = screeningClaim(saved, 'some_pass');
  assert.doesNotMatch(translated.means + translated.what_would_establish_it.join(), /[\u3400-\u9fff]/u);
  for (const text of ['hc50_random_forest_baseline','mic_gram_negative_random_forest_baseline','0.4335','0.5108']) assert.ok(translated.means.includes(text));
  assert.match(translated.means, /does not mean they are low-hemolysis/);
  assert.match(translated.means, /cannot establish.*safe in a mouse/);
  assert.deepEqual(translated.what_would_establish_it,['a measured red-cell hemolysis assay']);
  assert.equal(JSON.stringify(saved),before);
  assert.equal(screeningClaim(saved,'some_pass',true).means,saved.means);
});

test('none-pass is not translated into a passing result', () => {
  const claim = {...saved, means:`这条线由 ${models}（${stats}）的排序来画。没有候选清过它，而就算清过了，${tail}`};
  const text = screeningClaim(claim,'none_pass').means;
  assert.match(text,/Nothing cleared it/);
  assert.doesNotMatch(text,/they rank above it/);
  assert.match(text,/0.4335/);
});

test('new bilingual findings use the saved language fields and switch back', () => {
  const claim = {...saved, means_en:'Saved English model explanation.', means_zh:saved.means,
    what_would_establish_it_en:['a measured red-cell hemolysis assay'],what_would_establish_it_zh:['实测溶血（RBC）实验']};
  assert.equal(screeningClaim(claim,'some_pass').means,claim.means_en);
  assert.equal(screeningClaim(claim,'some_pass',true).means,claim.means_zh);
  assert.equal(screeningClaim(screeningClaim(claim,'some_pass',true),'some_pass').means,claim.means_en);
});

test('older English findings also support switching to Chinese without changing statistics', () => {
  const english = screeningClaim(saved,'some_pass');
  const chinese = screeningClaim(english,'some_pass',true);
  assert.match(chinese.means,/清过这条线/);
  assert.match(chinese.means,/0.5108/);
  assert.deepEqual(chinese.what_would_establish_it,['实测溶血（RBC）实验']);
});

test('non-safety criteria retain the MIC interpretation without adding a hemolysis assay', () => {
  const claim={...saved,is_a_safety_requirement:false,what_would_establish_it:[]};
  const translated=screeningClaim(claim,'some_pass');
  assert.match(translated.means,/not comparable between laboratories/);
  assert.deepEqual(translated.what_would_establish_it,[]);
});
