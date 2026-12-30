import test from 'node:test';
import assert from 'node:assert/strict';
import { createTextReveal } from '../../frontend/studio/lib/text-reveal.ts';

test('only received text is revealed progressively and large bursts catch up within 450 ms', () => {
  const reveal = createTextReveal();
  const text = 'A long response with measured evidence and clearly stated limits. '.repeat(50);
  assert.equal(reveal.update(text, true, 0), '');
  const partial = reveal.advance(60);
  assert.ok(partial.length > 0 && partial.length < text.length);
  assert.ok(text.startsWith(partial));
  assert.equal(reveal.advance(450), text);
  assert.equal(reveal.pending, false);
});

test('frequent incoming updates do not starve the display or replay already shown text', () => {
  const reveal = createTextReveal(); let target = '', previous = '';
  for (let now = 0; now < 1000; now += 10) {
    target += ' next'; reveal.update(target, true, now);
    if (now % 30 === 0) {
      const shown = reveal.advance(now);
      assert.ok(shown.startsWith(previous)); assert.ok(target.startsWith(shown)); previous = shown;
    }
  }
  assert.ok(previous.length > target.length / 2);
  assert.equal(reveal.advance(1450), target);
});

test('a revised or shortened answer atomically replaces obsolete text', () => {
  const reveal = createTextReveal('Earlier answer');
  reveal.update('Earlier answer with buffered text', true, 0); reveal.advance(30);
  assert.equal(reveal.update('Corrected answer', true, 50), 'Corrected answer');
  assert.equal(reveal.pending, false); assert.equal(reveal.advance(600), 'Corrected answer');
  assert.equal(reveal.update('', true, 700), '');
});

test('stop, hidden page and reduced motion reveal saved content immediately without a leftover animation', () => {
  const reveal = createTextReveal();
  const partial = 'The actual saved partial response.';
  reveal.update(partial, true, 0); reveal.advance(30);
  assert.equal(reveal.update(partial, false, 40), partial);
  assert.equal(reveal.pending, false); assert.equal(reveal.advance(800), partial);
  assert.equal(reveal.update(partial + ' New received content.', false, 900), partial + ' New received content.');
});

test('opening saved history has no replay and final punctuation is never lost', () => {
  const text = 'Saved response: 中文、English, and a final period.';
  const reveal = createTextReveal(text);
  assert.equal(reveal.value, text); assert.equal(reveal.pending, false);
  reveal.update(text + '\nDone.', true, 20); reveal.update(text + '\nDone.', true, 30);
  assert.equal(reveal.advance(500), text + '\nDone.');
});

test('emoji, combining marks and Chinese use complete graphemes', () => {
  const text = '中文 👩🏽‍🔬 e\u0301 🧑‍🚀 🇨🇳 完整';
  const boundaries = new Set([0, ...Array.from(new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(text), p => p.index + p.segment.length)]);
  const reveal = createTextReveal(); reveal.update(text, true, 0);
  for (let now = 0; now <= 600; now += 10) assert.ok(boundaries.has(reveal.advance(now).length));
  assert.equal(reveal.value, text);
});
