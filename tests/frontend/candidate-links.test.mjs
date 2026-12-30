import assert from 'node:assert/strict';
import test from 'node:test';
import { candidateBlocks, decodeLabel, encodeLabel, markCandidateLinks } from '../../frontend/studio/lib/candidate-links.ts';

const thread = 'thread_1234567890abcdef1234';
const file = 'file_abcdef1234567890abcd';

/** The markers survive the same Markdown -> sanitize path the workspace uses. */
const rendered = (markdown) => markCandidateLinks(markdown)
  .split(/\n{2,}/).filter(Boolean).map(block => `<p>${block}</p>`).join('');

test('a candidates link becomes one table block with its own label', () => {
  const blocks = candidateBlocks(rendered(`Here they are.\n\n[First round](candidates:${file})\n\nOrder these.`), thread);
  assert.equal(blocks.length, 3);
  assert.equal(blocks[0].kind, 'html');
  assert.deepEqual(
    { kind: blocks[1].kind, attachmentId: blocks[1].attachmentId, label: blocks[1].label, candidateIds: blocks[1].candidateIds },
    { kind: 'table', attachmentId: file, label: 'First round', candidateIds: undefined });
  assert.match(blocks[2].html, /Order these/);
});

test('a fragment narrows the table to named candidates', () => {
  const blocks = candidateBlocks(rendered(`[Shortlist](candidates:${file}#AMP-0ca1e8-019,AMP-0ca1e8-027)`), thread);
  assert.deepEqual(blocks[0].candidateIds, ['AMP-0ca1e8-019', 'AMP-0ca1e8-027']);
});

test('candidate ids that are not plain identifiers are dropped, never forwarded', () => {
  const blocks = candidateBlocks(rendered(`[X](candidates:${file}#AMP-1,<script>,AMP-2)`), thread);
  assert.deepEqual(blocks[0].candidateIds, ['AMP-1', 'AMP-2']);
});

test('a label carrying markup cannot escape through the marker', () => {
  const label = '<img src=x onerror=alert(1)>';
  const marked = markCandidateLinks(`[${label}](candidates:${file})`);
  assert.ok(!marked.includes('<'), 'the marker itself contains no markup');
  assert.equal(decodeLabel(encodeLabel(label)), label);
});

test('prose without a candidates link renders through the original single-block path', () => {
  const html = '<p>Nothing to see.</p>';
  assert.deepEqual(candidateBlocks(html, thread), [{ kind: 'html', html }]);
});

test('an unrelated or missing thread never renders a table', () => {
  const html = rendered(`[Round](candidates:${file})`);
  assert.deepEqual(candidateBlocks(html, undefined), [{ kind: 'html', html }]);
  assert.deepEqual(candidateBlocks(html, 'not-a-thread'), [{ kind: 'html', html }]);
});

test('a link to something that is not a saved file id stays ordinary text', () => {
  const markdown = '[Round](candidates:../../etc/passwd)';
  assert.equal(markCandidateLinks(markdown), markdown);
});
