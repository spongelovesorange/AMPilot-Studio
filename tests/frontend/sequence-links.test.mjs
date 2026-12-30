import assert from 'node:assert/strict';
import test from 'node:test';
import { pinDocumentSequenceLinks, stripBogusSequenceScheme, unescapeReferenceLinks, linkBareReferences } from '../../frontend/studio/lib/sequence-links.ts';
const thread = 'thread_1234567890abcdef1234';
const id = 'research_1234567890abcdef1234';
const figure = 'research_abcdef1234567890abcd';
const href = `/#sequence/${thread}/${id}`;
const map = { [id]: { version: 2, figure_id: figure } };
const photo = `![Stored map](figure:${figure})`;

test('legacy document links are pinned by the still-included original figure', () => {
  const content = `${photo}\n\n[Explore](${href})`;
  assert.equal(pinDocumentSequenceLinks(content, thread, map), `${photo}\n\n[Explore](${href}?version=2)`);
});
test('missing map or unknown version is explicit instead of guessed', () => {
  assert.match(pinDocumentSequenceLinks(`[Explore](${href})`, thread, map), /original version unspecified/);
  assert.match(pinDocumentSequenceLinks(`${photo}\n[Explore](${href})`, thread, {}), /original version unspecified/);
});
test('pinned versions and other research links keep their own meaning', () => {
  const pinned = `[Read](${href}?version=1)`;
  assert.equal(pinDocumentSequenceLinks(pinned, thread, map), pinned);
  assert.equal(pinDocumentSequenceLinks(`${photo}\n[Explore](${href})`, 'thread_abcdef1234567890abcd', map), `${photo}\n[Explore](${href})`);
});

test('a bogus "sequence:" scheme prefix is stripped, not left as a dead link', () => {
  // Regression: the model sometimes writes `sequence:/#sequence/...`,
  // pattern-matching the source:/document: link conventions it sees
  // elsewhere. No "sequence:" scheme is ever registered by the app's
  // router, so that link was previously inert -- unclickable in chat and
  // invisible to the inline-embed detector, even though the /#sequence/...
  // path itself is perfectly well-formed and already handled.
  assert.equal(stripBogusSequenceScheme(`[Open](sequence:${href})`), `[Open](${href})`);
  // A correctly-formed link (no prefix) passes through unchanged.
  assert.equal(stripBogusSequenceScheme(`[Open](${href})`), `[Open](${href})`);
  // Unrelated "sequence:" text elsewhere is left alone -- only the specific
  // link-destination pattern is touched.
  assert.equal(stripBogusSequenceScheme('The sequence: ATCG is 4 bases long'), 'The sequence: ATCG is 4 bases long');
});

test('an escaped bracket in front of an app link is dropped', () => {
  // A live answer wrote `\[Report title](document:artifact_...)`. Markdown read the
  // escape literally, so the saved report arrived in the conversation as raw link
  // text with its identifier on the following line instead of as a link.
  assert.equal(unescapeReferenceLinks('详细报告：\\[镜片表面固定化方案](document:artifact_077a2c1259944144991e)'),
               '详细报告：[镜片表面固定化方案](document:artifact_077a2c1259944144991e)');
  assert.equal(unescapeReferenceLinks('\\[候选批次](candidates:file_274df83be86341f19dff#AMP-1,AMP-2)'),
               '[候选批次](candidates:file_274df83be86341f19dff#AMP-1,AMP-2)');
  assert.equal(unescapeReferenceLinks(`\\![Stored map](figure:${figure})`), `![Stored map](figure:${figure})`);
});
test('an escaped bracket that is not one of these links keeps its escape', () => {
  const kept = '\\[not a link] and \\[label](https://example.com)';
  assert.equal(unescapeReferenceLinks(kept), kept);
});

test('a reference written without link text still becomes a link', () => {
  // A live answer cited `[source:s_6a447c8db11d]` with no label, so Markdown left
  // the brackets alone and the reader got an identifier to look at.
  assert.equal(linkBareReferences('见 [source:s_6a447c8db11d] 的说明'),
               '见 [来源](source:s_6a447c8db11d) 的说明');
  assert.equal(linkBareReferences('[document:artifact_077a2c1259944144991e]'),
               '[文档](document:artifact_077a2c1259944144991e)');
});
test('a reference that already has link text is left alone', () => {
  const written = '[Mel4 涂层镜片](source:s_6a447c8db11d)';
  assert.equal(linkBareReferences(written), written);
  assert.equal(linkBareReferences('[普通方括号] 不动'), '[普通方括号] 不动');
});

test('the label a bare reference gets is in the language of the answer it sits in', () => {
  // 来源 and 文档 were hard-coded, so an English answer rendered
  // "see [来源](source:s_...)" -- the one word the reader has to click, in the wrong
  // language. Markdown.vue already works out the language of the text it is rendering.
  assert.equal(linkBareReferences('see [source:s_6a447c8db11d] for the assay', false),
               'see [source](source:s_6a447c8db11d) for the assay');
  assert.equal(linkBareReferences('[document:artifact_077a2c1259944144991e]', false),
               '[document](document:artifact_077a2c1259944144991e)');
  // Unchanged for a Chinese answer, which is what the default still is.
  assert.equal(linkBareReferences('见 [source:s_6a447c8db11d] 的说明', true),
               '见 [来源](source:s_6a447c8db11d) 的说明');
});
