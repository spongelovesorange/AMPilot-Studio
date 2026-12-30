/** Name the model a number came from, on the card where a researcher reads it.
 *
 * The HC50 note on the candidate table said "The HC50 baseline's held-out R² is -0.0253"
 * for whatever model had answered. -0.0253 is the external HemoPI2 model's held-out
 * R-squared; this repository's own HC50 baseline reaches +0.193 on its own split. So the
 * interface was reporting one model's failure under another model's name, on the row a
 * reader uses to decide whether a peptide is safe enough to carry forward.
 *
 * The attribution was never missing from the data. milestones.py puts model_name into
 * endpoint_model_quality beside held_out_r2, and reports.py:937 already prints it. Only
 * this second reader dropped it -- which is the shape of the defect, not the wording.
 *
 * messageAttribution below is the same defect one level up: the label under a reply named
 * the model the turn ASKED for, and after a saturated upstream pool sent the call
 * elsewhere, that is not the model that wrote the text.
 */
export type ModelQuality = { model_name?: string | null; held_out_r2?: number | null;
                             ranks_candidates?: boolean | null } | null | undefined;

/** The model's own name, or a neutral stand-in that does not claim to be a specific model. */
export function attributedModel(quality: ModelQuality, zh = false): string {
  const named = (quality?.model_name || '').trim();
  return named || (zh ? 'HC50 模型' : 'the HC50 model');
}

/** The sentence under a predicted HC50, with the model named and its R-squared quoted. */
export function hc50ModelNote(quality: ModelQuality, zh = false): string {
  const r2 = quality?.held_out_r2;
  if (typeof r2 !== 'number') {
    return zh ? '这些都是本地基线模型的探索性预测，不是实测值。'
              : 'These are exploratory local baseline predictions, not measurements.';
  }
  if (r2 > 0) {
    return zh ? '这些都是本地基线模型的探索性预测，不是实测值。'
              : 'These are exploratory local baseline predictions, not measurements.';
  }
  const model = attributedModel(quality, zh);
  return zh
    ? `${model}的留出 R² 为 ${r2}，不能用来给安全性排序；这里的比值只用于对照你给的门槛。`
    : `The held-out R² of ${model} is ${r2}, so it cannot rank safety. `
      + 'The ratio is here to check against a threshold you set, nothing more.';
}


export type AnsweredTask = { model?: string | null; answered_by?: string | null } | null | undefined;

/** The label under a reply: the model that actually wrote it, and why it is not the one asked for.
 *
 * A turn requested on gpt-5.4-mini was answered by claude-haiku-5-5, because the first
 * model's upstream pool was full and the engine walked to the next allowed model. The
 * label went on reading "GPT-5.4 mini", which on a measurement workbench is a provenance
 * error: everything else in the interface says which model produced which number.
 *
 * `answered_by` is the ordered list of models that actually answered, so a turn that
 * switched part-way says so rather than quietly reporting its last model as the only one.
 */
export function messageAttribution(task: AnsweredTask, displayName: (id: string) => string,
                                   zh = false): { label: string; title: string } | null {
  if (!task) return null;
  const chain = String(task.answered_by || '').split(',').map(part => part.trim()).filter(Boolean);
  const requestedId = String(task.model || '');
  // Nothing answered yet -- a turn still running, or one that failed before any model
  // did. The request is all there is to show, and it is not a claim about authorship.
  if (!chain.length) return requestedId ? { label: displayName(requestedId), title: '' } : null;
  const requested = requestedId && !chain.includes(requestedId) ? displayName(requestedId) : '';
  const title = [
    // Historical turns can have changed models for several reasons. The author
    // field records who answered, not whether a queue was full or a call timed out.
    requested && (zh ? `选择的是 ${requested}；实际回答的是 ${chain.map(displayName).join('、')}`
                     : `${requested} was selected; answered by ${chain.map(displayName).join(', ')}`),
    chain.length > 1 && (zh ? `本轮依次由：${chain.map(displayName).join('、')}`
                            : `This turn ran on, in order: ${chain.map(displayName).join(', ')}`),
  ].filter(Boolean).join('\n');
  return {
    label: displayName(chain[chain.length - 1])
           + (chain.length > 1 ? (zh ? ' · 本轮换过模型' : ' · switched mid-turn') : ''),
    title,
  };
}
