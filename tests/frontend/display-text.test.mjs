import test from 'node:test';
import assert from 'node:assert/strict';
import { sourceTitle, progressText, programQuestionText, taskFailureText } from '../../frontend/studio/lib/display-text.ts';

test('a saved shortlist question uses English for the program-authored explanation', () => {
  const saved = '这是后面所有步骤的对象：制剂、生产路线和交接文档都是为你选中的这几条写的。订肽和做构建都按条计价，也按条花时间。';
  const english = programQuestionText(saved);
  assert.match(english, /formulation, the production route and the handoff/);
  assert.doesNotMatch(english, /[\u3400-\u9fff]/u);
  assert.equal(programQuestionText(saved.replace('。订', '。\n订')), english);
  assert.equal(programQuestionText(english, true), saved);
  assert.equal(programQuestionText(saved, true), saved);
});

test('question translations preserve unknown prose, recommendations and submitted IDs', () => {
  for (const text of ['009 + 007 + 001', 'I would start with 009 + 007 + 001.', '用户补充的实验背景。'])
    assert.equal(programQuestionText(text), text);
  assert.equal(programQuestionText('这批都先留着'), 'Keep the whole batch for now');
  assert.equal(programQuestionText(undefined), '');
});

test('source titles decode double entities and strip formatting as pure text', () => {
  assert.equal(sourceTitle('H&amp;lt;sub&amp;gt;2&amp;lt;/sub&amp;gt;O &amp;amp; &lt;i&gt;Bacillus subtilis&lt;/i&gt;'), 'H2O & Bacillus subtilis');
  assert.equal(sourceTitle('<i>Bacillus subtilis</i> <jats:italic>activity</jats:italic>'), 'Bacillus subtilis activity');
  assert.equal(sourceTitle('&#x3C;sup&#x3E;2+&#x3C;/sup&#x3E; &alpha; &mu;g'), '2+ α μg');
  assert.equal(sourceTitle('A<br/>B'), 'A B');
});

test('normal numeric and variable comparisons remain intact', () => {
  for (const input of ['p<0.5 and p>0.1', 'A < B > C', 'x<y and z>0', 'x<i and z>0', 'MIC ≤ 4 μM']) assert.equal(sourceTitle(input), input);
  assert.equal(sourceTitle('p &lt;0.5 and n &gt;10'), 'p <0.5 and n >10');
});

test('source markup never runs and the original value remains unchanged', () => {
  const source = { title: '&lt;img src=x onerror="alert(1)"&gt;Study<script>alert(2)</script>' };
  const original = source.title;
  assert.equal(sourceTitle(source.title), 'Study');
  assert.equal(source.title, original);
  assert.equal(sourceTitle(null), '');
});

test('long generic model waits use concise honest labels with complete explanatory text', () => {
  const text = 'The model is still preparing its response. Saved analyses remain available; you can stop or redirect the research.';
  assert.deepEqual(progressText(text), { label: 'Preparing the response', description: text });
  const retry = 'The model returned an empty response. Retrying once using the saved research context.';
  assert.deepEqual(progressText(retry), { label: 'Retrying the response', description: retry });
  assert.deepEqual(progressText('Evaluating candidate 2 of 8'), { label: 'Evaluating candidate 2 of 8', description: '' });
});

test('a Chinese conversation gets Chinese fallback labels, not English chrome', () => {
  const text = 'The model is still preparing its response. Saved analyses remain available; you can stop or redirect the research.';
  // This asserted `description: text` until 2026-10-16 -- a Chinese label above an English
  // sentence, which is the "English chrome" the test's own name is against. The description
  // is the part the researcher actually reads while waiting, and in a real Chinese session
  // this line appeared eight times in one turn.
  assert.deepEqual(progressText(text, true),
    { label: '正在准备回复', description: '模型仍在准备回复。已保存的分析仍然可用；你可以停止或改变方向。' });
  assert.deepEqual(progressText('', true), { label: '正在处理研究内容', description: '' });
});

// --- the reader's language, not the thread's ---
import { inReadersLanguage } from '../../frontend/studio/lib/display-text.ts';

const STEP = {
  name: '制剂方案', name_zh: '制剂方案', name_en: 'Formulation',
  gives: '这一步给出什么', gives_zh: '这一步给出什么', gives_en: 'what this step gives',
};

test('an English rail never prints the Chinese stage name', () => {
  // It printed "Still open 制剂方案 this was skipped earlier" -- the note resolved for the
  // reader, the stage name resolved for the thread, side by side in one sentence.
  assert.equal(inReadersLanguage(STEP, 'name'), 'Formulation');
  assert.equal(inReadersLanguage(STEP, 'gives'), 'what this step gives');
  assert.ok(!/[一-鿿]/.test(inReadersLanguage(STEP, 'name')));
});

test('a Chinese rail still gets Chinese', () => {
  assert.equal(inReadersLanguage(STEP, 'name', true), '制剂方案');
});

test('a step saved before the pair existed falls back to what it has', () => {
  assert.equal(inReadersLanguage({ name: 'Shortlist' }, 'name'), 'Shortlist');
  assert.equal(inReadersLanguage({ name_en: '', name: 'Shortlist' }, 'name'), 'Shortlist');
});

test('a missing step is empty, never undefined on screen', () => {
  assert.equal(inReadersLanguage(null, 'name'), '');
  assert.equal(inReadersLanguage(undefined, 'gives', true), '');
  assert.equal(inReadersLanguage({}, 'name'), '');
});

test('a Chinese reader gets the progress line in Chinese, with its numbers intact', () => {
  // Measured in a real Chinese session: these four arrived in English beside a fully
  // translated interface, "Evaluating candidate N of 16" eight times in a row.
  const evaluating = progressText('Evaluating candidate 7 of 16: properties, models, and database neighbors', true);
  assert.equal(evaluating.label, '正在评估第 7 条候选（共 16 条）');
  assert.ok(!/[A-Za-z]{4}/.test(evaluating.description), 'the description is translated too, not left in English');

  assert.equal(progressText('Running AMP-Select on 16 candidates', true).label,
    '正在对 16 条候选运行 AMP-Select');
  assert.equal(progressText('Macrel did not run for this batch; its endpoint falls back to the local models.', true).label,
    'Macrel 未对这批运行');
  assert.equal(progressText('TC-SRF: 15/16 accepted · sampling 2 · chunk 2/6', true).label,
    'TC-SRF：已接受 15/16 · 采样 2 · 分块 2/6');
});

test('the retry notice names the model it fell back to, in both languages', () => {
  const zh = progressText('The model stopped responding before it sent anything. Retrying once with gpt-5-mini at medium reasoning effort; saved work is kept.', true);
  assert.equal(zh.label, '无响应，改用 gpt-5-mini 重试', 'which model answered is provenance');
  assert.ok(zh.description.includes('改用 gpt-5-mini') && zh.description.includes('medium'));
  const en = progressText('The model stopped responding before it sent anything. Retrying once with gpt-5-mini at medium reasoning effort; saved work is kept.', false);
  assert.equal(en.label, 'No response, retrying with gpt-5-mini');
  assert.ok(!/[\u4e00-\u9fff]/.test(en.label + en.description));
  // A single-model deployment has no fallback to name, and must not grow a blank one.
  const alone = progressText('The model stopped responding before it sent anything. Retrying once at low reasoning effort; saved work is kept.', true);
  assert.equal(alone.label, '无响应，正在重试');
  assert.ok(!alone.description.includes('改用'));
});

test('the hung-call retry notice reads in both languages and keeps the effort it names', () => {
  const zh = progressText('The model stopped responding before it sent anything. Retrying once at medium reasoning effort; saved work is kept.', true);
  assert.equal(zh.label, '无响应，正在重试');
  assert.ok(zh.description.includes('medium'), 'the effort it stepped down to is still visible');
  assert.ok(zh.description.includes('已保存的工作保留'));

  // Without a step down -- already at the lowest effort -- the clause is simply absent.
  assert.ok(!progressText('The model stopped responding before it sent anything. Retrying once; saved work is kept.', true)
    .description.includes('推理强度'));

  const en = progressText('The model stopped responding before it sent anything. Retrying once at medium reasoning effort; saved work is kept.', false);
  assert.equal(en.label, 'No response, retrying');
  assert.ok(!/[一-鿿]/.test(en.label + en.description), 'and an English reader sees no Chinese');
});

test('an English reader is unaffected by the Chinese cases', () => {
  for (const text of ['Evaluating candidate 7 of 16: properties, models, and database neighbors',
                      'Running AMP-Select on 16 candidates',
                      'TC-SRF: 15/16 accepted · sampling 2 · chunk 2/6',
                      'The model is still preparing its response. Saved analyses remain available; you can stop or redirect the research.']) {
    const out = progressText(text, false);
    assert.ok(!/[一-鿿]/.test(out.label + out.description), `leaked Chinese into: ${text}`);
  }
});


test('the saved production-route card is readable without changing scientific details or choice values', () => {
  const title = '这三条的生产路线走化学合成还是重组表达？';
  const detail = '适合这三条 12 aa 短肽；最快，分子形式最明确，不需要切除融合标签。';
  assert.match(programQuestionText(title), /three candidates/);
  assert.match(programQuestionText(detail), /three 12 aa peptides/);
  const entity = '&#x9002;合以后放大量或想走表达路线；但要先定 backbone 和融合/切割方式，交接内容会变成构建而不是订肽。';
  assert.doesNotMatch(programQuestionText(entity), /[\u3400-\u9fff]|&#/u);
  assert.match(programQuestionText(entity), /backbone and fusion\/cleavage/);
  assert.equal(programQuestionText('化学合成'), 'Chemical synthesis');
});


test('reply recovery, timeouts and input limits have distinct Chinese messages', () => {
  const retry = 'The model reached its reply limit. Retrying this response once on the same model.';
  assert.match(progressText(retry, true).description, /同一模型重试一次/);
  assert.equal(progressText(retry, false).description, retry);
  assert.match(taskFailureText('The model exhausted its response budget before finishing.', true), /输出额度/);
  assert.match(taskFailureText('The model service reported a context limit (HTTP 400).', true), /上下文容量/);
  assert.match(taskFailureText('This turn reached its total time limit.', true), /总时限/);
  assert.match(taskFailureText('This turn reached its 32-call recovery limit.', true), /32 次/);
  assert.equal(taskFailureText('Unknown status', true), 'Unknown status');
});

test('every retry opening is translated, and the model it kept is named', () => {
  // Three openings reach this mapper, each with its own cause, and only the third was
  // matched: the other two fell past every case to the raw-text branch, so a Chinese
  // session read "The model service had no capacity for this model. Retrying once with
  // the same selected..." -- English, cut mid-sentence at 87 characters, beside a fully
  // translated interface. The capacity one is not rare; the relay returns 429 whenever
  // its upstream pool for a model is full.
  const capacity = progressText('The model service had no capacity for this model. Retrying once with the same selected model at low reasoning effort; saved work is kept.', true);
  assert.equal(capacity.label, '模型服务暂时没有余量，正在重试');
  assert.ok(!/[A-Za-z]{4}/.test(capacity.label), 'no English left in the label');
  assert.ok(capacity.description.includes('没有余量'), 'and the sentence is translated too');

  const discarded = progressText("The model's reply ended early and was discarded; no tool call ran. Retrying once at low reasoning effort; saved work is kept.", true);
  assert.equal(discarded.label, '回复中断已丢弃，正在重试');

  // "the same selected model" used to be captured as the single word "the", so the
  // interface read 改用 the 重试 -- and because the capture stopped there, the effort
  // clause after it never matched, dropping the part that says the retry is weaker.
  assert.ok(!capacity.description.includes('改用 the'), 'never the article');
  assert.ok(capacity.description.includes('仍用所选模型'), 'it says the model did not change');
  assert.ok(capacity.description.includes('推理强度降为 low'), 'and that the retry is weaker');

  // Unchanged: a real model name is still carried through.
  const swapped = progressText('The model service had no capacity for this model. Retrying once with gpt-5-mini at medium reasoning effort; saved work is kept.', true);
  assert.equal(swapped.label, '模型服务暂时没有余量，改用 gpt-5-mini 重试');
  assert.equal(progressText('The model service had no capacity for this model. Retrying once with gpt-5-mini; saved work is kept.', false).label,
               'No capacity, retrying with gpt-5-mini');
});

test('the saturation wait and an endpoint-qualified model both survive the trip', () => {
  // This sentence is emitted one statement before the three retry openings, in the same
  // branch, and matched no case: a Chinese session read it in English, cut at 87 characters.
  const waiting = progressText('The model service is at capacity. Waiting a few seconds and asking once more; saved work is kept.', true);
  assert.equal(waiting.label, '模型服务已满，稍后重试');
  assert.ok(!/[A-Za-z]{4}/.test(waiting.label));
  assert.ok(waiting.description.includes('已保存的工作保留'));

  // An allowed model id can be endpoint-qualified. [\w.\-]+ stopped at the '@', so the name
  // arrived truncated and the effort clause behind it stopped matching too.
  const qualified = progressText('The model stopped responding before it sent anything. Retrying once with gpt-5-mini@relay-2 at low reasoning effort; saved work is kept.', true);
  assert.equal(qualified.label, '无响应，改用 gpt-5-mini@relay-2 重试');
  assert.ok(qualified.description.includes('推理强度降为 low'), 'and the effort clause still matches');
});
