/**
 * What the measurement planner sends, built where it can be tested.
 *
 * The panel is a form and the endpoint is strict, and the gap between them is where the
 * defects live: a blank row in the readings table is not a reading, a sequence typed in
 * lower case is the same peptide, and a reading whose value never got typed is not a
 * measurement at all. Each of those reached the endpoint as a 400 before this function
 * existed, which is a worse way to find out than a test.
 */
export type ReadingRow = { sequence?: string; value_um?: number | null; qualifier?: string };

export type PlanForm = {
  organism: string;
  candidateText: string;
  readings: ReadingRow[];
  decision: 'ranking' | 'threshold';
  thresholdUm: number;
  budget: number;
  selectionPolicy?: 'greedy_mean' | 'random' | 'target_contrast_weighted';
};

export type PlanRequest = {
  candidates: { sequence: string; organism: string }[];
  reference_measurements: { sequence: string; organism: string; qualifier: string; value_um: number }[];
  decision: string;
  threshold_um: number;
  budget: number;
  selection_policy: string;
};

/** The candidate sequences in a textarea, in order, without blanks or duplicates. */
export function candidateSequences(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const token of String(text || '').split(/[\s,;]+/)) {
    const sequence = token.trim().toUpperCase();
    if (!sequence || seen.has(sequence)) continue;
    seen.add(sequence);
    out.push(sequence);
  }
  return out;
}

export type PlanIssue = { field: 'organism' | 'candidates' | 'readings' | 'settings'; en: string; zh: string };
const validSequence = (value: string) => /^[ACDEFGHIKLMNPQRSTVWY]{1,200}$/.test(value);

/** Show incomplete data before submission; never silently plan without a started reading. */
export function planIssues(form: PlanForm): PlanIssue[] {
  const issues: PlanIssue[] = [];
  const add = (field: PlanIssue['field'], en: string, zh: string) => issues.push({ field, en, zh });
  const sequences = candidateSequences(form.candidateText);
  if (!String(form.organism || '').trim()) add('organism', 'Enter the organism you are studying.', '请填写研究的菌种。');
  if (!sequences.length) add('candidates', 'Add at least one candidate sequence.', '请至少添加一条候选序列。');
  if (sequences.length > 50) add('candidates', 'Use up to 50 distinct candidates per plan.', '每次最多规划 50 条不同候选。');
  const invalid = sequences.findIndex(sequence => !validSequence(sequence));
  if (invalid >= 0) add('candidates', `Candidate ${invalid + 1}: use 1–200 standard one-letter amino acid codes, without labels or modifications.`, `候选 ${invalid + 1}：请使用 1–200 个标准单字母氨基酸代码，不含名称或修饰。`);
  const started = (form.readings || []).filter(row => String(row.sequence || '').trim() || (row.value_um !== null && row.value_um !== undefined && String(row.value_um) !== ''));
  if (started.length > 50) add('readings', 'Use up to 50 reference readings.', '最多使用 50 条参考读数。');
  for (const [index, row] of (form.readings || []).entries()) {
    if (!started.includes(row)) continue;
    if (!validSequence(String(row.sequence || '').trim().toUpperCase()) || !Number.isFinite(Number(row.value_um)) || Number(row.value_um) <= 0 || !['=', '>', '<'].includes(String(row.qualifier))) {
      add('readings', `Reading ${index + 1}: enter a valid sequence and a positive concentration, or remove the row.`, `读数 ${index + 1}：请填写有效序列与正数浓度，或移除该行。`);
      break;
    }
  }
  if (form.decision === 'threshold' && (!Number.isFinite(Number(form.thresholdUm)) || Number(form.thresholdUm) <= 0)) add('settings', 'Set a positive threshold in µM.', '请设置大于零的阈值（µM）。');
  if (!Number.isInteger(Number(form.budget)) || Number(form.budget) < 0 || Number(form.budget) > 10 || String(form.budget) === '') add('settings', 'Choose a whole number of measurements from 0 to 10.', '测量数量须为 0–10 的整数。');
  return issues;
}

export function readyToPlan(form: PlanForm): boolean {
  return planIssues(form).length === 0;
}

export function planRequest(form: PlanForm): PlanRequest {
  const organism = String(form.organism || '').trim();
  return {
    candidates: candidateSequences(form.candidateText).map(sequence => ({ sequence, organism })),
    // A row with no sequence, or no value, is a row the researcher started and did not
    // finish. It is dropped here rather than sent as a measurement with a missing number.
    reference_measurements: (form.readings || [])
      .filter(row => String(row.sequence || '').trim() && Number(row.value_um) > 0)
      .map(row => ({
        sequence: String(row.sequence).trim().toUpperCase(),
        organism,
        qualifier: ['=', '>', '<'].includes(String(row.qualifier)) ? String(row.qualifier) : '=',
        value_um: Number(row.value_um),
      })),
    decision: form.decision === 'ranking' ? 'ranking' : 'threshold',
    threshold_um: Number(form.thresholdUm) > 0 ? Number(form.thresholdUm) : 8,
    selection_policy: form.selectionPolicy || 'greedy_mean',
    budget: Math.max(0, Math.min(10, Math.floor(Number(form.budget) || 0))),
  };
}
