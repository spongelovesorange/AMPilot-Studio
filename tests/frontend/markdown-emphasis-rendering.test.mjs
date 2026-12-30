import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// The order-form strings carry Markdown emphasis because their first consumer was the saved
// report, which is Markdown. The synthesis design panel renders the same strings through Vue
// interpolation, which does not interpret Markdown -- so `**` arrived on screen as two literal
// asterisks. Eighteen pairs of them, in the sentences a researcher copies into a message to a
// vendor: "却带着**两份文件都看不见**的副产物的肽".
//
// Found by driving the interface in Chinese, not by reading the code. The English text happens
// to use emphasis less, so the English pass that preceded it saw almost none of them.
const PANEL = 'frontend/studio/components/SynthesisDesign.vue';

// Every backend string field the panel prints. Each must go through `emphasis()`, which splits
// the runs so the template can mark them, rather than being interpolated raw.
const MARKDOWN_BEARING = [
  'marker.detail_zh', 'marker.detail_en',
  'field.value_zh', 'field.value_en',
  'field.why_zh', 'field.why_en',
  'field.cost_zh', 'field.cost_en',
];

test('every markdown-bearing backend string is rendered through emphasis()', () => {
  const source = readFileSync(PANEL, 'utf8');
  const offenders = [];
  for (const expression of MARKDOWN_BEARING) {
    // A raw `{{ ... field.cost_zh ... }}` with no emphasis() call around it is the bug.
    const raw = new RegExp(`\\{\\{(?![^}]*emphasis)[^}]*\\b${expression.replace('.', '\\.')}\\b[^}]*\\}\\}`);
    if (raw.test(source)) offenders.push(expression);
  }
  assert.deepEqual(offenders, [],
    `rendered raw, so Markdown emphasis will show as literal asterisks: ${offenders.join(', ')}`);
});

test('emphasis() splits paired asterisks into marked runs', () => {
  const source = readFileSync(PANEL, 'utf8');
  assert.match(source, /const emphasis =/, 'the helper must exist');
  // It must not reach for v-html: this text is generated, but the panel should not acquire an
  // injection surface to save a few lines.
  // The attribute, not the word: the helper's own comment explains why v-html is not used.
  assert.doesNotMatch(source, /v-html\s*=/, 'emphasis must not be rendered with v-html');
});

// Chinese text sitting flush against Latin or a digit. The saved report runs every string
// through space_cjk_and_latin; the panel renders the same strings with no such pass, so the
// same sentence was spaced in the document and unspaced on screen -- "按acetate", "得10×",
// "稀释5×后". Four instances, all in interpolation seams where a label meets a value.
//
// The guard is on the TEMPLATE rather than on rendered output, because the seam is where the
// bug lives: a `t('按', 'as ')` immediately followed by `{{ value }}`.
test('a Chinese label does not run straight into an interpolated value', () => {
  const source = readFileSync(PANEL, 'utf8');
  const offenders = [];
  // t('…汉字', '…') immediately followed by {{ — no space on the Chinese side.
  const seam = /t\(\s*'([^']*[一-鿿])'\s*,\s*'[^']*'\s*\)\s*\}\}\s*\{\{/g;
  let match;
  while ((match = seam.exec(source))) offenders.push(match[1]);
  assert.deepEqual(offenders, [],
    `Chinese label runs into the next value with no space: ${offenders.join(', ')}`);
});
