import test from 'node:test';
import assert from 'node:assert/strict';
import { parseResearchMarkdown } from '../../frontend/studio/lib/markdown-parser.ts';

test('Chinese quotes touching bold delimiters render the reported reply correctly', () => {
  const html = parseResearchMarkdown('如果你问的是**“在 AMP 研究里最常被提到、最经典、最有名”**的那个。\n\n但如果你问的是**“真正作为天然广谱抗菌肽里最经典、最常出现在教材和综述里”**，常见候选还有：');
  assert.equal((html.match(/<strong>/g) || []).length, 2);
  assert.ok(html.includes('<strong>“在 AMP 研究里最常被提到、最经典、最有名”</strong>的那个'));
  assert.ok(!html.includes('**'));
});
test('CJK punctuation, nested emphasis and Latin prose keep their meaning', () => {
  for (const text of ['前**含标点。**后', '前**（一项建议）**后', '中文**“*待验证*”**仍是建议']) {
    assert.ok(parseResearchMarkdown(text).includes('<strong>'));
  }
  assert.equal(parseResearchMarkdown('A **careful** answer with *limits*.'), '<p>A <strong>careful</strong> answer with <em>limits</em>.</p>\n');
});
test('literal stars, escaped Markdown, code and sequence-like identifiers stay literal', () => {
  const html = parseResearchMarkdown('`前**“原文”**后`\n\n\\*\\*不是加粗\\*\\*\n\n```txt\n前**“代码”**后\nA_B_C\n```');
  assert.ok(html.includes('<code>前**“原文”**后</code>'));
  assert.ok(html.includes('<p>**不是加粗**</p>'));
  assert.ok(html.includes('前**“代码”**后\nA_B_C'));
  assert.ok(!html.includes('<strong>'));
});
test('tables and research citations survive inline emphasis parsing', () => {
  const html = parseResearchMarkdown('| 说明 | 证据 |\n| --- | --- |\n| **“待验证”**的建议 | [原文](#source:s_abcdef012345) |');
  assert.ok(html.includes('<table>'));
  assert.ok(html.includes('<strong>“待验证”</strong>的建议'));
  assert.ok(html.includes('href="#source:s_abcdef012345"'));
});
test('streaming prefixes recover into the same completed Markdown as saved history', () => {
  const text = '先看**“证据与缺失信息”**，再决定。\n\n- **支持**：初步观察\n- **缺失**：重复验证';
  for (let index = 0; index <= text.length; index++) assert.equal(typeof parseResearchMarkdown(text.slice(0, index)), 'string');
  assert.ok(parseResearchMarkdown(text).includes('<strong>“证据与缺失信息”</strong>'));
  assert.ok(parseResearchMarkdown(text).includes('<ul>'));
});
