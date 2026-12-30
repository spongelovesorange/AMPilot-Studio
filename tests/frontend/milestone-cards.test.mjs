import { test } from 'node:test';
import assert from 'node:assert/strict';
import { activeGateEntries, latestScreenings, newestPerThing, cardIdentity, basisIsARepeat, destinationReading, handoffFinding, handoffGaps, reportContinuation } from '../../frontend/studio/lib/milestone-cards.ts';

test('correcting the same screening result replaces its obsolete provenance', () => {
  const original = {kind:'screening',item_id:'eval',gate:{min_length:12,exclude_oxidation_liability:false},
    gate_source:'researcher_stated',passed:16,evaluated:16,verdict:'some_pass',passing_candidate_ids:['016','001']};
  const corrected = {...original,gate_source:'assistant_proposed',gate:{exclude_oxidation_liability:false,min_length:12},passing_candidate_ids:['001','016']};
  const different = {...corrected,gate:{min_length:14}};
  assert.deepEqual(latestScreenings([original,corrected,different]),[corrected,different]);
  assert.equal(original.gate_source,'researcher_stated');
});

test('disabled exclusions are not displayed as active criteria; zero remains a value', () => {
  assert.deepEqual(activeGateEntries({exclude_oxidation_liability:false,exclude_cysteine:true,min_net_charge:0,max_length:20}),
    [['exclude_cysteine',true],['min_net_charge',0],['max_length',20]]);
});

test('old handoff findings render in English without mutating saved history', () => {
  const codes = ['candidate_scope', 'candidate_identity', 'predictive_evidence', 'molecular_form', 'production_route', 'candidate_dna', 'formulation', 'experiment_brief'];
  for (const code of codes) {
    const check = Object.freeze({ code, finding: '这一轮没有把任何候选交接下去' });
    assert.doesNotMatch(handoffFinding(check), /[\u3400-\u9fff]/u);
    assert.equal(handoffFinding(check, true), check.finding);
  }
  assert.equal(handoffFinding({code:'candidate_identity', finding:'旧记录', finding_en:'Specific recorded finding.'}), 'Specific recorded finding.');
});

test('scope is omitted only when known inapplicable; real candidate gaps remain', () => {
  const checks = [{code:'candidate_scope'}, {code:'candidate_identity'}, {code:'formulation', status:'not_applicable'}];
  assert.deepEqual(handoffGaps({open_checks:checks}).map(c=>c.code), ['candidate_scope', 'candidate_identity']);
  assert.deepEqual(handoffGaps({open_checks:checks, candidate_scope_applicable:false}).map(c=>c.code), ['candidate_identity']);
  assert.equal(checks.length, 3);
});

test('report continuations point to the exact document and preserve previous answers', () => {
  for (const direction of ['refine', 'compare', 'validation']) {
    const prompt = reportContinuation({artifact_id:'artifact_saved'}, direction);
    assert.match(prompt, /\]\(document:artifact_saved\)/);
    assert.match(prompt, /Do not repeat answered questions or generate another candidate batch/);
    assert.match(prompt, /two or three/);
    assert.doesNotMatch(prompt, /[\u3400-\u9fff]/u);
    assert.match(reportContinuation({artifact_id:'artifact_saved'}, direction, true), /保留已经确定/);
  }
});

const savedFoodTension = Object.freeze({
  matrix: 'food_matrix', matrix_name: '食品基质（生物防腐）',
  charge_bin: 'high_positive', monovalent_mM: 100,
  reading: '这一批的生成条件是高净正电，而它最终要去的是食品基质（生物防腐）。',
});

test('an already saved Chinese batch note renders in English without regenerating the batch', () => {
  const before = JSON.stringify(savedFoodTension);
  const text = destinationReading(savedFoodTension);
  assert.doesNotMatch(text, /[\u3400-\u9fff]/u);
  assert.match(text, /high net positive charge/);
  assert.match(text, /Food matrix \(biopreservation\)/);
  assert.match(text, /100 mM/);
  assert.match(text, /broth MIC does not extrapolate/);
  assert.equal(JSON.stringify(savedFoodTension), before);
  // Switching the UI back uses the same saved record, not a translated mutation.
  assert.equal(destinationReading(savedFoodTension, true), savedFoodTension.reading);
  assert.equal(destinationReading(savedFoodTension, false), text);
});

test('the translated destination keeps the actual matrix, charge bin and saved salt value', () => {
  const text = destinationReading({...savedFoodTension, matrix: 'respiratory_mucus',
    matrix_name: '气道黏液 / 囊性纤维化痰液', charge_bin: 'positive', monovalent_mM: 135});
  assert.match(text, /Airway mucus \/ CF sputum/);
  assert.match(text, /135 mM/);
  assert.doesNotMatch(text, /Food matrix|100 mM|high net positive/);
  for (const salt of [null, 0, 50])
    assert.doesNotMatch(destinationReading({...savedFoodTension, monovalent_mM: salt}), /Monovalent salt/);
});

test('localized readings take precedence, and an existing English reading is preserved', () => {
  const bilingual = {...savedFoodTension, reading_en: 'The stored English explanation.', reading_zh: '已保存的中文说明。'};
  assert.equal(destinationReading(bilingual), bilingual.reading_en);
  assert.equal(destinationReading(bilingual, true), bilingual.reading_zh);
  const english = {...savedFoodTension, reading: 'This is the original English explanation.'};
  assert.equal(destinationReading(english), english.reading);
  assert.match(destinationReading(english, true), /食品基质/);
});

test('an unfamiliar matrix never leaks its Chinese name into the English fallback', () => {
  const text = destinationReading({...savedFoodTension, matrix: 'custom_matrix', matrix_name: '自定义环境'});
  assert.match(text, /the selected environment/);
  assert.doesNotMatch(text, /[\u3400-\u9fff]/u);
});

/** The three cards a real E. coli run produced for one handoff document. */
const handoff = (version, checks) => ({
  kind: 'document', artifact_id: 'artifact_52bb', title: '008 的 1S/SUMO 构建交接',
  version, open_checks: checks.map(code => ({ code, finding: code })),
});

test('one document saved three times is one card, the newest', () => {
  const kept = newestPerThing([
    handoff(1, ['predictive_evidence', 'formulation']),
    handoff(2, ['predictive_evidence', 'formulation']),
    handoff(3, ['predictive_evidence']),
  ]);
  assert.equal(kept.length, 1, 'three saves of one document rendered as three handoffs');
  assert.equal(kept[0].version, 3);
});

test('a gap the researcher has since closed stops being reported', () => {
  // The formulation review ran between version 2 and version 3. While all three cards
  // were shown, the interface went on saying the formulation was missing -- twice,
  // after it had been done.
  const kept = newestPerThing([
    handoff(1, ['predictive_evidence', 'formulation']),
    handoff(2, ['predictive_evidence', 'formulation']),
    handoff(3, ['predictive_evidence']),
  ]);
  const codes = kept.flatMap(card => card.open_checks.map(check => check.code));
  assert.deepEqual(codes, ['predictive_evidence']);
});

test('two different documents both stay', () => {
  const kept = newestPerThing([
    { kind: 'document', artifact_id: 'a', version: 1 },
    { kind: 'document', artifact_id: 'b', version: 1 },
  ]);
  assert.equal(kept.length, 2);
});

test('a card with nothing to identify it is an event, and events do not collapse', () => {
  // Two assay-condition cards in one thread are two separate pieces of work.
  const cards = [{ kind: 'assay_conditions' }, { kind: 'assay_conditions' }];
  assert.equal(newestPerThing(cards).length, 2);
  assert.equal(cardIdentity(cards[0]), '');
});

test('a saved batch is a thing too, and is identified by its file', () => {
  const kept = newestPerThing([
    { kind: 'candidate_batch', attachment_id: 'file_239c', rows: 16 },
    { kind: 'candidate_batch', attachment_id: 'file_239c', rows: 16 },
  ]);
  assert.equal(kept.length, 1);
});

test('order is kept, so the conversation still reads chronologically', () => {
  const kept = newestPerThing([
    { kind: 'candidate_batch', attachment_id: 'f1' },
    { kind: 'document', artifact_id: 'a', version: 1 },
    { kind: 'formulation' },
    { kind: 'document', artifact_id: 'a', version: 2 },
  ]);
  assert.deepEqual(kept.map(c => c.kind), ['candidate_batch', 'formulation', 'document']);
});

test('a threshold sweep explains itself once, not once per threshold', () => {
  // The live shape: one evaluation, three gates, identical model basis on all three.
  const basis = [{ criterion: 'min_selectivity_index', is_a_safety_requirement: true,
                   means: '清过这条线，说明在 hemopi2_hc50_external 给出的排序里，它们排在你画的线之上。',
                   what_would_establish_it: ['实测溶血（RBC）实验'] }];
  const sweep = [2, 3, 5].map(ratio => ({
    kind: 'screening', gate: { min_selectivity_index: ratio }, gate_source: 'assistant_proposed',
    evaluated: 16, what_a_pass_establishes: basis }));
  assert.deepEqual(basisIsARepeat(sweep), [false, true, true]);
});

test('a card resting on a different basis keeps its own explanation', () => {
  const safety = [{ criterion: 'min_selectivity_index', is_a_safety_requirement: true,
                    means: '这条线由溶血模型来画。', what_would_establish_it: ['实测溶血（RBC）实验'] }];
  const potency = [{ criterion: 'max_predicted_mic_um', is_a_safety_requirement: true,
                     means: '这条线由 MIC 模型来画。', what_would_establish_it: ['实测 MIC'] }];
  const cards = [{ gate_source: 'assistant_proposed', evaluated: 16, what_a_pass_establishes: safety },
                 { gate_source: 'assistant_proposed', evaluated: 16, what_a_pass_establishes: potency },
                 { gate_source: 'assistant_proposed', evaluated: 16, what_a_pass_establishes: safety }];
  assert.deepEqual(basisIsARepeat(cards), [false, false, true]);
});

test('a threshold the researcher set is not a repeat of one the software proposed', () => {
  // "这个门槛是我提的，你还没确认" hangs off the same flag, and it is only true for one
  // of these two. Collapsing them would put the disclaimer on the researcher's own number.
  const claims = [{ criterion: 'min_selectivity_index', is_a_safety_requirement: true,
                    means: '同一段依据。', what_would_establish_it: ['实测溶血（RBC）实验'] }];
  const cards = [{ gate_source: 'assistant_proposed', evaluated: 16, what_a_pass_establishes: claims },
                 { gate_source: 'researcher_stated', evaluated: 16, what_a_pass_establishes: claims }];
  assert.deepEqual(basisIsARepeat(cards), [false, false]);
});

test('a single screening card always carries its own explanation', () => {
  assert.deepEqual(basisIsARepeat([{ gate_source: 'assistant_proposed', what_a_pass_establishes: [] }]), [false]);
  assert.deepEqual(basisIsARepeat([]), []);
});
