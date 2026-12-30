/** What the conversation shows, out of what the log recorded.
 *
 * A milestone is an event: "the handoff was saved". A document is an object. Saving
 * one three times emitted three cards with the same artifact_id and versions 1, 2, 3,
 * and the conversation stacked all three.
 *
 * That was not only noise. The handoff's open checks are part of the card, so v1 and
 * v2 carried "the formulation is not written into the handoff yet" -- true when they
 * were written, and false by v3, which was saved after the formulation review ran. The
 * interface went on reporting a resolved gap as open, twice, under the researcher's
 * own completed work.
 *
 * So: cards that name the same thing collapse to the newest. Nothing is hidden -- the
 * surviving card says which version it is. Cards with nothing to be identified by are
 * events rather than objects, and are left alone.
 */
export type Card = Record<string, any>;

/** A later screen may correct the provenance of exactly the same result. */
export function latestScreenings(cards: Card[]): Card[] {
  const latest = new Map<string, Card>();
  for (const card of cards.filter(entry => entry.kind === 'screening')) {
    const gate = Object.entries(card.gate || {}).sort(([a], [b]) => a.localeCompare(b));
    const key = JSON.stringify([card.item_id, gate, card.verdict, card.passed,
      card.evaluated, [...(card.passing_candidate_ids || [])].sort()]);
    latest.set(key, card);
  }
  return [...latest.values()];
}

export function activeGateEntries(gate: Card = {}): [string, any][] {
  return Object.entries(gate).filter(([, value]) => value !== false && value !== null
    && value !== undefined && value !== '');
}

// Names of the matrices that can produce this charge-masking note. Old milestones
// saved only the Chinese `reading`, even in English conversations. Translate the
// deterministic note from its saved fields; never rewrite the saved batch or ask
// the generator to run again. These names match amp.formulation.matrices.
const DESTINATION_NAMES: Record<string, [string, string]> = {
  tear_film: ['泪液 / 眼表', 'Tear film / ocular surface'],
  material_surface: ['器械 / 材料表面', 'Device or material surface'],
  respiratory_mucus: ['气道黏液 / 囊性纤维化痰液', 'Airway mucus / CF sputum'],
  milk: ['牛奶（乳房炎、乳品）', 'Milk (mastitis, dairy)'],
  saliva: ['唾液 / 口腔', 'Saliva / oral cavity'],
  food_matrix: ['食品基质（生物防腐）', 'Food matrix (biopreservation)'],
};
const hasChinese = (text: string) => /[\u3400-\u9fff]/u.test(text);

// Compatibility for old milestones which saved only Chinese program findings.
// These are check codes, not user-authored scientific conclusions. New cards
// carry both languages from the server; no stored research is rewritten here.
const LEGACY_HANDOFF_FINDINGS: Record<string, [string, string]> = {
  candidate_scope: ['未包含已评估候选的交接编号。文献推荐本身可以是一份完整答复；若要交接候选，需要记录选择。', 'No evaluated candidate IDs were included in this handoff. A literature-based recommendation can stand on its own; a candidate handoff needs a recorded selection.'],
  candidate_identity: ['缺少候选与原始序列的一致性记录', 'The link between candidates and their original sequences has not been recorded.'],
  predictive_evidence: ['预测不足以支持生物性能排序；候选应作为探索性比较组', 'The predictions do not support ranking biological performance; treat the candidates as an exploratory comparison panel.'],
  molecular_form: ['末端、修饰及目标产物形式尚未记录；计算默认值不等于制备决定', 'Termini, modifications and intended product form are not recorded; computational defaults are not preparation decisions.'],
  production_route: ['制备路线待比较；此项不阻止已有结果交付', 'The production route remains to be compared; this does not prevent delivery of existing results.'],
  candidate_dna: ['尚无完整候选构建 DNA；参考骨架地图不代表 AMP 已插入', 'No complete candidate construct DNA is recorded. A reference backbone map does not establish that the AMP was inserted.'],
  formulation: ['需要一次保存过的、至少评审了一条候选的制剂评审；交接说明不计入', 'A saved formulation review assessing at least one candidate is still needed; prose in the handoff field does not count as that review.'],
  experiment_brief: ['实验交接需要写明比较、对照、读数和继续或停止的依据', 'The experiment handoff needs comparisons, controls, readouts and criteria for continuing or stopping.'],
};

export function handoffFinding(check: Card, zh = false): string {
  const localized = check[`finding_${zh ? 'zh' : 'en'}`];
  if (typeof localized === 'string' && localized.trim()) return localized;
  const saved = typeof check.finding === 'string' ? check.finding : '';
  if (saved && hasChinese(saved) === zh) return saved;
  return LEGACY_HANDOFF_FINDINGS[check.code]?.[zh ? 0 : 1] || saved;
}

export function handoffGaps(card: Card): Card[] {
  return (card.open_checks || []).filter((check: Card) =>
    check.status !== 'not_applicable' && check.status !== 'recorded'
    && !(check.code === 'candidate_scope' && card.candidate_scope_applicable === false));
}

export function reportContinuation(card: Card, direction: 'refine' | 'compare' | 'validation', zh = false): string {
  const report = `[${zh ? '已保存报告' : 'saved report'}](document:${card.artifact_id})`;
  const directions = {
    refine: ['找出仍会改变方案的未决输入，先问最重要的一项，给我 2–3 个容易理解的选项；如果需要数值而我不知道，请允许保留未知，不替我编造。', 'Identify the unresolved inputs that could change the design. Ask about the most important one first, with two or three understandable choices. If a number is needed and I do not know it, let me leave it unknown instead of inventing a value.'],
    compare: ['对比报告中的推荐方案和一个有依据的替代方案，说明权衡；若需要我做选择，给我 2–3 个清晰选项。', 'Compare the recommended design with one evidence-backed alternative and explain the trade-offs. If a choice is needed from me, offer two or three clear options.'],
    validation: ['梳理该方案需要哪些验证，区分已知依据与尚未证实的结论；先确认最影响验证计划的一项未决信息，给我 2–3 个清晰选项。', 'Outline what would need validation for this design, distinguishing existing evidence from unverified claims. First clarify the unresolved input that most affects that plan, with two or three clear options.'],
  };
  return zh
    ? `请读取${report}和已回答的问题。${directions[direction][0]} 保留已经确定的场景与选择，不重复问已回答的问题，也不要重新生成候选。`
    : `Read the ${report} and my previous answers. ${directions[direction][1]} Preserve the established use case and choices. Do not repeat answered questions or generate another candidate batch.`;
}

export function destinationReading(card: Card, zh = false): string {
  const localized = card[`reading_${zh ? 'zh' : 'en'}`];
  if (typeof localized === 'string' && localized.trim()) return localized;
  const saved = typeof card.reading === 'string' ? card.reading : '';
  if (saved && hasChinese(saved) === zh) return saved;
  if (!['positive', 'high_positive'].includes(card.charge_bin))
    return zh ? '这条已保存的环境说明暂无中文版本。' : 'This saved environment note is not available in English.';

  const named = card[`matrix_name_${zh ? 'zh' : 'en'}`];
  const originalName = typeof card.matrix_name === 'string' ? card.matrix_name : '';
  const name = (typeof named === 'string' && named.trim() ? named : '')
    || DESTINATION_NAMES[card.matrix]?.[zh ? 0 : 1]
    || (originalName && hasChinese(originalName) === zh ? originalName : '')
    || (zh ? '所选使用环境' : 'the selected environment');
  const salt = card.monovalent_mM;
  // Same threshold as design_vs_environment.py; the concentration is the stored
  // matrix value, not a new estimate or a measurement on these candidates.
  const salty = typeof salt === 'number' && Number.isFinite(salt) && salt > 50;
  const high = card.charge_bin === 'high_positive';
  if (zh) {
    const saltClause = salty ? `那里的单价盐是 ${salt} mM，已经在阳离子肽开始掉效力的 50 mM 之上；` : '';
    return `这一批的生成条件是${high ? '高' : ''}净正电，而它最终要去的是${name}。${saltClause}`
      + `而且${name}会直接结合阳离子肽。正电仍然可能是合理的起点，`
      + `所以这不是叫你别这么做，而是：这一批被偏向的那个性质，好处到${name}这一层就停了，而且肉汤里测出来的 MIC 不能外推过去。`
      + '要在设计阶段处理它，通常是压低疏水性，或者把这件事留给制剂和给药方式，而不是继续加电荷。';
  }
  const saltClause = salty ? ` Monovalent salt there is ${salt} mM, already above the 50 mM where many cationic peptides start losing potency.` : '';
  return `This batch is being conditioned on ${high ? 'high ' : ''}net positive charge, and its destination is ${name}.${saltClause}`
    + ` ${name} binds cationic peptides directly. Positive charge may still be the right starting point, so this is not an argument against the run.`
    + ` It is that the property this batch is biased toward stops paying at ${name}, and that a broth MIC does not extrapolate there.`
    + ' Handling it at the design stage usually means lowering hydrophobicity, or leaving it to formulation and route rather than adding more charge.';
}

export function cardIdentity(card: Card): string {
  const thing = card.artifact_id || card.attachment_id;
  return thing ? `${card.kind}:${thing}` : '';
}

export function newestPerThing(cards: Card[]): Card[] {
  const latest = new Map<string, Card>();
  for (const card of cards) {
    const key = cardIdentity(card);
    if (key) latest.set(key, card);          // rows arrive in order; the last one wins
  }
  return cards.filter(card => {
    const key = cardIdentity(card);
    return !key || latest.get(key) === card;
  });
}

/** Which of a run of screening cards has to carry the explanation behind them.
 *
 * One turn swept three thresholds -- SI>=2, >=3, >=5 -- over the same evaluation, and
 * each card printed the same six lines: which models drew the line, what clearing it
 * does not show, and "I proposed this threshold; you have not agreed to it". The only
 * things that differed were the ratio and the list of IDs, and they were buried under
 * three copies of the identical caveat.
 *
 * The caveat is about the models behind the gate, not about the number, so it belongs
 * to the sweep rather than to each card. It stays on the first card that carries it,
 * where it is read before any of the numbers. A card whose basis differs -- a different
 * criterion, a threshold the researcher set rather than one proposed -- is not a repeat
 * and keeps its own.
 */
export function screeningBasis(card: Card): string {
  const claims = (card.what_a_pass_establishes || [])
    .filter((claim: Card) => claim.is_a_safety_requirement)
    .map((claim: Card) => [claim.means, claim.what_would_establish_it]);
  // gate_source and evaluated are what the two disclaimers hang off -- "I proposed this
  // threshold" and "screened only the N I shortlisted". Two cards agreeing on both say the
  // same thing about both, so the second one is a repeat.
  return JSON.stringify([claims, card.gate_source, card.evaluated]);
}

export function basisIsARepeat(cards: Card[]): boolean[] {
  const first = new Map<string, number>();
  cards.forEach((card, index) => {
    const key = screeningBasis(card);
    if (!first.has(key)) first.set(key, index);
  });
  return cards.map((card, index) => first.get(screeningBasis(card)) !== index);
}
