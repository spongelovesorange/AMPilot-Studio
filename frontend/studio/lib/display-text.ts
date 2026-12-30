import { decodeHTMLStrict } from 'entities/decode';
const formattingTags = new Set('a abbr article b bdi bdo big blockquote body br caption cite code dd del details dfn div dl dt em font h1 h2 h3 h4 h5 h6 head hr html i img ins italic bold li mark ol p pre s small span strong sub sup table tbody td th thead title tr u ul'.split(' '));

/** Decode source metadata as text only; never insert the result as HTML. */
export function sourceTitle(value: unknown): string {
  let text = String(value ?? '');
  // Metadata can contain XML escaped again inside JSON or another HTML field.
  for (let pass = 0; pass < 5; pass++) {
    const decoded = decodeHTMLStrict(text);
    if (decoded === text) break;
    text = decoded;
  }
  return text
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<(script|style|template)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '')
    // Require a letter immediately after '<'. Comparisons such as <0.5,
    // < 0.5 and A < B > C therefore remain scientific text.
    .replace(/<\/?([A-Za-z][\w:.-]*)(\s+[^<>]*?)?\s*\/?>/g, (tag, name: string, attributes: string = '') => {
      if (!formattingTags.has(name.toLowerCase()) && !name.includes(':')) return tag;
      // A comparison such as x<i and y>0 is not an attributed italic tag.
      if (attributes.trim() && !attributes.includes('=')) return tag;
      return /^(br|hr|p|div)$/i.test(name) ? ' ' : '';
    })
    .replace(/\s+/g, ' ').trim();
}

/** The progress line a researcher watches, in the language they are reading.
 *
 * The backend writes these in English because it writes one string for every reader. A
 * Chinese session therefore showed "Evaluating candidate 7 of 16: properties, models, and
 * database neighbors" eight times in a row, beside a fully translated interface -- the same
 * leak this file already documents for next_step's stage names, one layer further out. The
 * cases below carry the numbers across rather than dropping them, because the count is the
 * part a researcher is actually reading.
 *
 * When a case matches, the DESCRIPTION is translated too. Leaving the English original there
 * was the earlier compromise and it put an untranslated sentence under a translated label.
 */
export function progressText(value: unknown, zh = false) {
  const text = sourceTitle(value);
  if (/^The model reached its reply limit/i.test(text))
    return { label: zh ? '正在从已保存的进度续接' : 'Resuming from saved work',
             description: zh ? '回复超出输出额度，正在用同一模型重试一次。未执行被截断的工具调用。' : text };
  if (/^The model is still preparing its response\b/i.test(text))
    return { label: zh ? '正在准备回复' : 'Preparing the response',
             description: zh ? '模型仍在准备回复。已保存的分析仍然可用；你可以停止或改变方向。' : text };
  // Emitted one statement before the three retry openings below, in the same branch, and it
  // matched no case here: a Chinese reader got it in English, truncated at 87 characters --
  // the exact leak the retry cases were written to close, one line earlier.
  if (/^The model service is at capacity\b/i.test(text))
    return { label: zh ? '模型服务已满，稍后重试' : 'At capacity, retrying shortly',
             description: zh ? '模型服务当前已满。等几秒后再问一次；已保存的工作保留。' : text };
  if (/^The model returned an empty response\b/i.test(text))
    return { label: zh ? '正在重试' : 'Retrying the response',
             description: zh ? '模型返回了空回复，正在用已保存的研究上下文重试一次。' : text };
  // All three openings the agent emits before a retry, not just the third. The other two
  // were never matched here, so they fell past every case to the raw-text branch and a
  // Chinese session showed "The model service had no capacity for this model. Retrying
  // once with the same selected..." -- English, cut mid-sentence at 87 characters, beside
  // a translated interface. The capacity one is not rare: the relay returns 429 when its
  // upstream pool for a model is full, and it clears in about twenty seconds.
  const RETRY_CAUSES: [RegExp, string, string, string][] = [
    [/^The model service had no capacity for this model\./i, '模型服务暂时没有余量', 'No capacity',
     '模型服务对这个模型暂时没有余量'],
    [/^The model's reply ended early and was discarded; no tool call ran\./i, '回复中断已丢弃',
     'Reply ended early', '模型的回复中途结束并已丢弃，没有工具被执行'],
    [/^The model stopped responding before it sent anything\./i, '无响应', 'No response',
     '模型在发出任何内容前停止响应'],
  ];
  const cause = RETRY_CAUSES.find(([pattern]) => pattern.test(text));
  if (cause && /Retrying once/i.test(text)) {
    const [, causeZh, causeEn, sentenceZh] = cause;
    // "the same selected model" first in the alternation: [\w.\-]+ captured only "the" out
    // of it, so the interface read 改用 the 重试 and silently dropped the effort clause
    // that follows, which is the part saying the retry is weaker than the first attempt.
    // [\w.\-]+ cannot span '@', and an allowed model id may be endpoint-qualified
    // (model@endpoint). For a cross-endpoint fallback the capture stopped at the '@', so the
    // name was published truncated AND the effort clause after it stopped matching -- the same
    // silent loss as the "the" bug, by a different character.
    const how = /Retrying once(?: with (the same selected model|[\w.\-@:/]+))?(?: at (\w+) reasoning effort)?/i.exec(text);
    const named = how?.[1] || '';
    const sameModel = /^the same selected model$/i.test(named);
    const withModel = sameModel ? '' : named;
    const atEffort = how?.[2] || '';
    // Which model answered is provenance, so it is said rather than implied -- a silent
    // swap would leave a researcher unable to tell which model wrote which turn.
    const detail = [withModel ? `改用 ${withModel}` : sameModel ? '仍用所选模型' : '',
                    atEffort ? `推理强度降为 ${atEffort}` : ''].filter(Boolean).join('、');
    const suffix = withModel ? `，改用 ${withModel} 重试` : '，正在重试';
    const suffixEn = withModel ? `, retrying with ${withModel}` : ', retrying';
    return { label: zh ? causeZh + suffix : causeEn + suffixEn,
             description: zh
               ? `${sentenceZh}，正在重试一次${detail ? `（${detail}）` : ''}；已保存的工作保留。`
               : text };
  }
  // The cases below translate for a Chinese reader and leave the English path byte for byte
  // as it was: it was already correct, and two of its assertions are older than this change.
  if (zh) {
    const evaluating = /^Evaluating candidate (\d+) of (\d+)\b/i.exec(text);
    if (evaluating)
      return { label: `正在评估第 ${evaluating[1]} 条候选（共 ${evaluating[2]} 条）`,
               description: /:/.test(text) ? '计算性质、模型预测与数据库近邻。' : '' };
    const selecting = /^Running AMP-Select on (\d+) candidates?\b/i.exec(text);
    if (selecting) return { label: `正在对 ${selecting[1]} 条候选运行 AMP-Select`, description: '' };
    if (/^Macrel did not run for this batch\b/i.test(text))
      return { label: 'Macrel 未对这批运行', description: '该端点回退到本地模型。' };
    const sampling = /^TC-SRF: (\d+)\/(\d+) accepted · sampling (\d+) · chunk (\d+)\/(\d+)/i.exec(text);
    if (sampling)
      return { label: `TC-SRF：已接受 ${sampling[1]}/${sampling[2]} · 采样 ${sampling[3]} · 分块 ${sampling[4]}/${sampling[5]}`,
               description: '' };
  }
  if (text.length > 96) return { label: text.slice(0, 87).replace(/\s+\S*$/, '') + '…', description: text };
  return { label: text || (zh ? '正在处理研究内容' : 'Working on the research'), description: '' };
}

/** Pick the field written in the reader's language, not the thread's.
 *
 * next_step carries `name` and `gives` already resolved -- but resolved against the
 * language of the conversation, which is decided when the step is computed and has nothing
 * to do with who is reading it. An English interface therefore printed
 * "Still open 制剂方案 this was skipped earlier", with the note correctly in English beside
 * a stage name left in Chinese, on the progress rail above every thread.
 *
 * The backend never dropped the alternative: next_step.py emits name_zh/name_en and
 * gives_zh/gives_en side by side, and its comment says why -- "a consumer may be writing in
 * the other language". Only this reader took the pre-resolved one.
 */
export function inReadersLanguage(row: Record<string, any> | null | undefined,
                                  field: string, zh = false): string {
  if (!row) return '';
  const picked = row[`${field}_${zh ? 'zh' : 'en'}`];
  if (typeof picked === 'string' && picked.trim()) return picked;
  const fallback = row[field];
  return typeof fallback === 'string' ? fallback : '';
}

// Exact program-authored text from studio.next_step, including older questions
// whose English title was saved alongside the default Chinese explanation.
// Unknown prose stays verbatim: this is not a translator for a researcher's
// notes, model claims, candidate IDs, or the value submitted by a radio option.
const QUESTION_TEXT: [string, string][] = [
  ['这一批里，哪几条往下走？', 'Which of these go forward?'],
  ['这是后面所有步骤的对象：制剂、生产路线和交接文档都是为你选中的这几条写的。订肽和做构建都按条计价，也按条花时间。',
    'Everything after this is about the ones you pick: the formulation, the production route and the handoff are written for them. Synthesis and construction are both priced and timed per peptide.'],
  ['这批都先留着', 'Keep the whole batch for now'],
  ['这几条的生产路线走化学合成还是重组表达？', 'Synthesis or recombinant expression for these?'],
  // Compatibility for the production-route card already saved before the
  // backend language fix. Display only; original choices remain the submitted values.
  ['这三条的生产路线走化学合成还是重组表达？', 'Chemical synthesis or recombinant expression for these three candidates?'],
  ['我会先从化学合成开始。它最省时间，也最适合这组三个短肽的当前目标；代价是如果后面要放大，再切到表达会是另一条路线。',
    'I would start with chemical synthesis. It is the quickest route and best fits the current goal for these three short peptides. The tradeoff is that switching to expression for later scale-up would require a separate route.'],
  ['适合这三条 12 aa 短肽；最快，分子形式最明确，不需要切除融合标签。',
    'Suited to these three 12 aa peptides; the quickest route, with a clearly defined molecular form and no fusion tag to remove.'],
  ['适合以后放大量或想走表达路线；但要先定 backbone 和融合/切割方式，交接内容会变成构建而不是订肽。',
    'Suited to later scale-up or an expression route; the backbone and fusion/cleavage strategy must be chosen first. The handoff becomes a construct rather than a peptide order.'],
  ['先不定', 'Leave it open for now'],
  ['如果你还想先看配方或实验结果，可以先把路线记为未定；代价是后面的订单或构建暂时不能收敛。',
    'Leave the route undecided while reviewing the formulation or experimental results. The tradeoff is that the peptide order or construct cannot yet be finalized.'],
  ['这决定的是订肽还是做构建：订购单和质粒图是两套完全不同的交接内容，周期、成本和能做出什么也不一样。',
    'It decides whether the handoff is an order form or a construct: those are different documents, different lead times and different limits on what can be made at all.'],
  ['化学合成', 'Chemical synthesis'],
  ['重组表达（E. coli）', 'Recombinant expression (E. coli)'],
  ['先不定，两条都留着', 'Leave it open for now'],
  ['这批要按哪个指标筛一遍？下面每一项后面是这批的实际分布。',
    "Which bar should this batch be screened against? Each option carries this batch's own distribution."],
  ['你已经有了一批算过性质的候选，但还没有给过可以筛的硬指标，所以“计算筛选”这一步一直没法开始。定下来之后，后面哪些候选进入合成和实验就有据可依，而不是凭印象挑。',
    'There is a characterised batch and no stated bar to check it against, so the screening step cannot start. With one on the record, which candidates go forward rests on a stated criterion rather than an impression.'],
  ['先不筛，我自己看全部', 'No filter -- show me all of them'],
];
const normalizedQuestionText = (text: string) => text.replace(/\s+/gu, '');
const questionTextLookup = new Map(QUESTION_TEXT.flatMap(pair => pair.map(text => [normalizedQuestionText(text), pair] as const)));

export function programQuestionText(value: unknown, zh = false): string {
  const text = typeof value === 'string' ? decodeHTMLStrict(value) : '';
  const pair = questionTextLookup.get(normalizedQuestionText(text));
  return pair ? pair[zh ? 0 : 1] : text;
}

/** Translate known server outcomes without hiding an unfamiliar error. */
export function taskFailureText(value: unknown, zh = false) {
  const text = String(value || '');
  if (!zh) return text;
  if (text.startsWith('The model exhausted its response budget'))
    return '模型用完了本次回复的输出额度。未发布不完整的回答，也未执行被截断的工具调用。重试可从已保存的进度继续。';
  if (text.startsWith('The service restarted.')) return '服务已重启。已保存的工作仍可用，可以继续本轮回复。';
  if (text.startsWith('The model stream '))
    return '模型返回的数据流中断或格式无效。已丢弃本次不完整的回复和工具调用，已保存的工作仍可用。';
  if (text.startsWith('The model service reported a context limit'))
    return '模型服务报告输入超出上下文容量。请缩小输入范围后继续，已保存的工作仍可用。';
  if (text.startsWith('The model service rejected the request size'))
    return '模型服务拒绝了过大的请求（HTTP 413）。请缩小输入范围后继续。';
  if (/^The (selected model .* did not respond|model or tool connection timed out)/.test(text))
    return '等待模型或工具响应超时。已保存的工作仍可用，可以重试。';
  if (text.startsWith('This turn reached its ')) {
    if (text.includes('32-call')) return '本轮已用完 32 次模型请求，包含重试和审核。可从已保存的进度继续。';
    if (text.includes('total time')) return '本轮已达到总时限。可从已保存的进度继续。';
    if (text.includes('cumulative model')) return '本轮已达到累计请求额度。可从已保存的进度继续。';
    if (/tool-call limit|bounded research budget/.test(text)) return '本轮已达到工具步骤上限。可从已保存的进度继续。';
  }
  return text;
}
