<script setup lang="ts">
/**
 * What a long turn has actually produced, shown while it is still running.
 *
 * A design turn can take twenty minutes. The candidates exist after four, the
 * endpoint screen after six, and until this existed none of it was visible: the
 * researcher watched one status line, and when the final report step failed the
 * whole wait bought nothing they could read. Each card is built from a saved
 * result, so the researcher can check real numbers and redirect early.
 *
 * Nothing here is written by the model. A card can only say what the stored
 * record supports.
 */
import { computed, ref } from 'vue';
import CandidateTable from './CandidateTable.vue';
import SynthesisDesign from './SynthesisDesign.vue';
import { cardContext, assayCardHeadline, deferredAssayCount, visibleAssayConditions } from '../lib/assay-disclosure.ts';
import { activeGateEntries, latestScreenings, basisIsARepeat, destinationReading, handoffFinding, handoffGaps, reportContinuation } from '../lib/milestone-cards.ts';
import { screeningClaim } from '../lib/screening-text.ts';
import { FlaskConical, FileText, Waves, ArrowUpRight } from './icons';
type Row = Record<string, any>;

type Card = Record<string, any>;
const props = defineProps<{ milestones: Card[]; threadId: string; zh?: boolean; live?: boolean; step?: string }>();
const emit = defineEmits<{ research: [id: string]; document: [id: string]; sequence: [id: string]; discuss: [text: string]; decide: [seed: Record<string, string>]; choose: [ids: string[]] }>();
const t = (cn: string, en: string) => (props.zh ? cn : en);

const cards = computed(() => props.milestones || []);
// One table per turn, from the most recent batch: re-keyed as milestones arrive so
// it picks up the endpoint columns the moment the evaluation saves them.
const sequenceFile = computed(() => {
  const withFile = cards.value.filter(card => card.attachment_id && ['candidate_batch', 'evaluation'].includes(card.kind));
  return withFile.length ? withFile[withFile.length - 1].attachment_id : '';
});
const batch = computed(() => cards.value.filter(card => card.kind === 'candidate_batch').at(-1));
const evaluation = computed(() => cards.value.filter(card => card.kind === 'evaluation').at(-1));
// Written here rather than taken from the server's English sentence, so the
// researcher reads it in the language the rest of the card is in.
const CRITERION_LABELS: Record<string, [string, string]> = {
  min_selectivity_index: ['HC50/MIC 选择性', 'HC50/MIC selectivity'],
  min_cytotoxicity_selectivity: ['IC50/MIC 细胞毒裕度', 'IC50/MIC cytotoxicity margin'],
  max_predicted_mic_um: ['预测 MIC', 'predicted MIC'],
  min_predicted_hc50_um: ['预测 HC50', 'predicted HC50'],
  min_length: ['长度', 'length'], max_length: ['长度', 'length'],
  min_net_charge: ['净电荷', 'net charge'], max_net_charge: ['净电荷', 'net charge'],
  exclude_cysteine: ['排除半胱氨酸', 'no cysteine'],
  exclude_oxidation_liability: ['排除易氧化残基', 'no oxidation liability'],
};
const label = (key: string, zh: boolean) => (CRITERION_LABELS[key] ? (zh ? CRITERION_LABELS[key][0] : CRITERION_LABELS[key][1]) : key);
function unusableModel(card: Record<string, any>) {
  return Object.keys(card.criteria_without_a_usable_model || {}).length > 0;
}
function unusableModelText(card: Record<string, any>) {
  const [field, items] = Object.entries(card.criteria_without_a_usable_model)[0] as [string, any[]];
  const worst = items[0];
  const r2 = typeof worst.held_out_r2 === 'number' ? worst.held_out_r2 : null;
  return t(
    `${label(field, true)} 依赖 ${worst.model_name}，其留出 R² 为 ${r2 ?? '未记录'}——${r2 !== null && r2 <= 0 ? '不如直接猜平均值' : '没有留出成绩'}，对它的输出设阈值只能说明模型，说明不了这批候选。数值仍然列出，只是不给通过/不通过的判定。`,
    `${label(field, false)} rests on ${worst.model_name}, whose held-out R² is ${r2 ?? 'not recorded'} — ${r2 !== null && r2 <= 0 ? 'no better than predicting the average' : 'no held-out score'}. A threshold on it would describe the model, not these candidates. The values are still listed; only the pass/fail is withheld.`);
}
function alternativesText(card: Record<string, any>) {
  return (card.checkable_instead || [])
    .map((option: any) => [...new Set(option.criteria.map((c: string) => label(c, props.zh)))].join(' / '))
    .join(t('、', ', '));
}
const EXCLUSION_LABELS: Record<string, [string, string]> = {
  length_outside_sanity_range: ['长度不在你要求的范围内', 'fell outside your residue range'],
  excessive_repeated_residue: ['有过长的单一残基重复', 'had a long single-residue repeat'],
  extreme_charge_proxy: ['净电荷过于极端', 'had an extreme net charge'],
  extreme_hydrophobicity_proxy: ['疏水性过于极端', 'had extreme hydrophobicity'],
  obvious_aggregation_risk_proxy: ['聚集风险明显偏高', 'looked strongly aggregation-prone'],
};
function shortfallText(shortfall: Record<string, unknown>) {
  const drawn = shortfall.sequences_drawn;
  const label = EXCLUSION_LABELS[shortfall.main_exclusion as string];
  const why = label ? t(label[0], label[1]) : t('未通过基本检查', 'did not pass the basic checks');
  const budget = shortfall.stopped_early === 'generation_time_budget';
  return t(
    ` · 共生成 ${drawn} 条，其余${why}${budget ? '；已到时间上限先返回' : ''}`,
    ` · ${drawn} were generated; the rest ${why}${budget ? ', and it stopped at its time budget' : ''}`);
}
// The agent may re-run the same gate while it works; one card per distinct
// requirement keeps the answer readable.
// Only the criteria the researcher stated as a safety requirement. A predicted-MIC gate
// carries its own caveat in the table already; a hemolysis gate presented as satisfied is
// the one that sends a peptide toward a mouse on an ordering.
function safetyClaims(card: Row) {
  return (card.what_a_pass_establishes || []).filter((claim: Row) => claim.is_a_safety_requirement)
    .map((claim: Row) => screeningClaim(claim, card.verdict, !!props.zh));
}
const screenings = computed(() => latestScreenings(cards.value));
// One turn swept three thresholds -- SI>=2, >=3, >=5 -- and each card printed the same six
// lines: which models drew the line, what clearing it does not show, and "I proposed this
// threshold; you have not agreed to it". The only things that differed were the ratio and
// the list of IDs, and they were buried under three copies of the identical caveat.
//
// The caveat is about the models behind the gate, not about the number, so it belongs to
// the sweep rather than to each card. It stays on the first card that carries it, where it
// is read before any of the numbers; the cards that repeat it show their own result only.
const basisRepeats = computed(() => basisIsARepeat(screenings.value));
const repeatsTheBasis = (_card: Row, index: number) => basisRepeats.value[index] === true;
const precedents = computed<Row[]>(() => cards.value.filter(card => card.kind === 'clinical_precedent').slice(-1));
const batchTension = computed<Row[]>(() => cards.value
  .filter(card => card.kind === 'candidate_batch' && card.conditioning_against_the_destination)
  .slice(-1).map(card => card.conditioning_against_the_destination));
const productionRoutes = computed(() => cards.value.filter(card => card.kind === 'production_route').slice(-1));
const assayConditions = computed(() => cards.value.filter(card => card.kind === 'assay_conditions').slice(-1));
// Eight rows arrived at once, unrequested, in front of someone who had never run the assay --
// about where working memory gives out, and at a moment they had asked about something else.
// The rows that decide whether the number means anything are shown; the refinements wait.
const allConditions = ref(false);
const shownConditions = (card: Row) => visibleAssayConditions(card.conditions, allConditions.value);
const cardHeadline = (card: Card) => assayCardHeadline(card, !!props.zh, allConditions.value);
const hiddenCount = (card: Row) => deferredAssayCount(card.conditions, allConditions.value);
const openAssay = ref('');
const others = computed(() => cards.value.filter(card => ['formulation', 'document', 'construct'].includes(card.kind)));
const documents = computed(() => cards.value.filter(card => card.kind === 'document' && card.artifact_id));
const documentsWithGaps = computed(() => documents.value.filter(card => handoffGaps(card).length));
const scopeNoteOnly = (card: Card) => handoffGaps(card).every(check => check.code === 'candidate_scope');
/** Formulation, separated from the rest of the open checks.
 *
 * Deciding what a peptide is formulated into -- and whether that survives where it has
 * to work -- is the step this workbench exists for, and the one most design tools skip.
 * As one bullet in a list of gaps it read like a missing field. It is the difference
 * between a sequence and something a bench can take forward, so it gets said properly.
 */
const missingFormulation = (card: Card) => handoffGaps(card).find(c => c.code === 'formulation');
const otherGaps = (card: Card) => handoffGaps(card).filter(c => c.code !== 'formulation');

const num = (value: any, digits = 2) => (typeof value === 'number' ? value.toFixed(digits) : '—');
const proposed = (card: Record<string, any>) => card.gate_source === 'assistant_proposed';
// The candidate batch this screening ran against, so "3 / 4" beside a table of
// sixteen says which four.
const batchSize = (card: Record<string, any>) => {
  const evaluation = cards.value.find(entry => entry.kind === 'evaluation' && entry.item_id === card.item_id)
    || cards.value.find(entry => entry.kind === 'evaluation');
  return evaluation?.evaluated ?? 0;
};
const subset = (card: Record<string, any>) => {
  const total = batchSize(card);
  return typeof card.evaluated === 'number' && total > card.evaluated;
};

const criterionLabel = (key: string) => ({
  min_selectivity_index: t('HC50/MIC 比值', 'HC50/MIC ratio'),
  max_predicted_mic_um: t('预测 MIC', 'predicted MIC'),
  min_predicted_hc50_um: t('预测 HC50', 'predicted HC50'),
  min_length: t('最短长度', 'minimum length'), max_length: t('最长长度', 'maximum length'),
  min_net_charge: t('最低计算净电荷（评估 pH）', 'minimum calculated charge (evaluation pH)'),
  max_net_charge: t('最高计算净电荷（评估 pH）', 'maximum calculated charge (evaluation pH)'),
  exclude_cysteine: t('排除半胱氨酸', 'no cysteine'),
  exclude_oxidation_liability: t('排除易氧化残基', 'no oxidation-sensitive residues'),
} as Record<string, string>)[key] || key;

function gateText(gate: Record<string, any> = {}) {
  return activeGateEntries(gate).map(([key, value]) => {
    if (typeof value === 'boolean') return criterionLabel(key);
    return `${criterionLabel(key)} ${key.startsWith('min_') ? '≥' : '≤'} ${value}`;
  }).join(' · ');
}

/**
 * Record the threshold as the researcher's own decision.
 *
 * A screening gate is a scientific choice, but the workspace only ever offered to
 * record one from a message the researcher had typed, so real sessions ended with
 * no decisions on file at all. This opens the editor prefilled; they still write
 * the final wording and confirm it.
 */
function record(card: Card) {
  emit('decide', {
    title: t(`筛选门槛：${gateText(card.gate)}`, `Screening gate: ${gateText(card.gate)}`),
    answer: t(`把 ${gateText(card.gate)} 作为这一轮候选筛选的硬门槛。`,
              `Treat ${gateText(card.gate)} as a hard gate for this round of candidate selection.`),
    rationale: card.verdict === 'none_pass'
      ? t(`按这个门槛，本批 ${card.evaluated} 条全部不通过（最高比值 ${num(card.best_selectivity_index)}）。`,
          `Under this gate none of the ${card.evaluated} candidates in this batch passes (best ratio ${num(card.best_selectivity_index)}).`)
      : t(`本批 ${card.evaluated} 条中有 ${card.passed} 条通过：${(card.passing_candidate_ids || []).join('、')}。`,
          `${card.passed} of ${card.evaluated} candidates pass: ${(card.passing_candidate_ids || []).join(', ')}.`),
    would_change_mind: t('拿到实测溶血数据后重新校准门槛，或换用经过验证的端点模型。',
                         'Measured hemolysis data, or a revalidated endpoint model, would justify revisiting this threshold.'),
  });
}

/**
 * The follow-up each open handoff check actually needs.
 *
 * A saved report lists its gaps as a table of sentences; a researcher reading
 * "formulation route not yet written into the handoff" has no way to act on it
 * from there. These turn the gap into the next message.
 */
const FOLLOW_UPS: Record<string, [string, string]> = {
  formulation: ['根据已选定的候选和我的应用场景，查一下制剂/载体的文献证据，给我 2-3 条可比较的路线和它们的关键差别，写进交接稿。',
                'Review formulation and carrier evidence for the selected candidates and my application, give me two or three comparable routes with the differences that matter, and write them into the handoff.'],
  production_route: ['比较化学合成和重组表达两条制备路线对这几条候选的利弊，给出推荐和你推荐它的理由。',
                     'Compare chemical synthesis against recombinant expression for these candidates, and recommend one with the reason it wins.'],
  molecular_form: ['确认一下分子形式：末端化学、是否需要酰胺化、有无修饰。告诉我每种选择对合成成本和后续实验的影响。',
                   'Settle the molecular form: terminal chemistry, whether amidation is needed, any modifications. Tell me what each choice costs in synthesis and downstream work.'],
  candidate_dna: ['我要走重组表达。帮我找一个合适的公开骨架并导入，然后给我看候选插入后的质粒图。',
                  'I want the recombinant route. Find and import a suitable public backbone, then show me the plasmid map with the candidate inserted.'],
  experiment_brief: ['把实验交接写完整：每一步的比较、对照、读数，以及什么结果算通过、什么算淘汰。',
                     'Complete the experiment handoff: comparison, controls, readout for each step, and the results that mean continue versus stop.'],
  predictive_evidence: ['这批的预测证据不足以排序。告诉我哪些端点是真空白，以及用最少的实验去补哪一个最划算。',
                        'The predictions here cannot rank these candidates. Tell me which endpoints are genuinely missing and which single experiment closes the most valuable gap.'],
};
const followUp = (code: string) => FOLLOW_UPS[code];

/** Turn a failed screen into the question the researcher should now be asked. */
function reconsider(card: Card) {
  emit('discuss', t(
    `这批没有候选满足 ${gateText(card.gate)}。请直接告诉我三条路的取舍：降低门槛、换约束重新生成、还是先做一轮溶血实测再选。不要在不满足要求的情况下给我推荐名单。`,
    `Nothing in this batch meets ${gateText(card.gate)}. Lay out the trade-off between lowering the threshold, regenerating under different constraints, and running an experimental hemolysis screen first. Do not give me a shortlist that does not meet the requirement.`));
}
</script>

<template>
  <!-- Saved results look finished. A researcher who sees a completed candidate
       table while the turn is still running reasonably concludes the answer is
       done, then watches a spinner with no idea what it is for. Say both things
       here, where the table is: these are saved, and the turn is still going,
       and this is what it is doing now. -->
  <p v-if="live" class="milestone-live" role="status">
    <span class="milestone-live-dot"></span>
    <span>{{ t('结果已保存。这一轮还在继续', 'These results are saved. The turn is still running') }}<template v-if="step"> · {{ step }}</template>{{ t('，完成后会在下面给出结论或向你提问。', '; it will finish with an answer or a question below.') }}</span>
  </p>
  <section v-if="cards.length" class="milestones" :aria-label="t('本次研究已产出的结果', 'Results produced so far')">
    <div v-if="batch" class="milestone-line">
      <FlaskConical :size="14" />
      <span>{{ t(`已生成 ${batch.count} 条候选`, `${batch.count} candidates generated`) }}<small v-if="batch.requested && batch.requested !== batch.count"> · {{ t(`请求 ${batch.requested} 条`, `${batch.requested} requested`) }}</small><small v-if="batch.shortfall" class="milestone-shortfall">{{ shortfallText(batch.shortfall) }}</small></span>
    </div>

    <div v-if="evaluation" class="milestone-line">
      <FlaskConical :size="14" />
      <span>
        {{ t(`已评估 ${evaluation.evaluated} 条`, `${evaluation.evaluated} evaluated`) }}
        <small v-if="evaluation.selectivity_distribution?.best != null">
          · {{ t('HC50/MIC 最高', 'best HC50/MIC') }} {{ num(evaluation.selectivity_distribution.best) }}
          · {{ t(`≥1 的有 ${evaluation.selectivity_distribution.at_or_above_1} 条`, `${evaluation.selectivity_distribution.at_or_above_1} at or above 1`) }}
        </small>
      </span>
    </div>

    <div v-for="(card, index) in precedents" :key="'prec' + index" class="milestone-precedent"
      :class="{ negative: card.negative || card.terminated }">
      <strong>{{ t('这个适应症已经有人走过', 'This indication has been taken into a clinic') }}</strong>
      <p class="precedent-headline">
        {{ t(`检索「${card.matched_on}」：${card.trials_matched} 个试验，最远到 ${card.furthest_phase} 期`,
             `"${card.matched_on}": ${card.trials_matched} trials, furthest phase ${card.furthest_phase}`) }}<template v-if="card.negative">
        · <b>{{ t(`${card.negative} 个报告阴性结果`, `${card.negative} reported a negative result`) }}</b></template><template v-if="card.terminated">
        · {{ t(`${card.terminated} 个中途终止`, `${card.terminated} terminated early`) }}</template>
      </p>
      <p v-if="card.drugs?.length" class="precedent-drugs">{{ t('涉及药物：', 'Drugs: ') }}{{ card.drugs.join(t('、', ', ')) }}</p>
      <ul v-if="card.trials?.length">
        <li v-for="trial in card.trials" :key="trial.title">
          <b>{{ trial.phase }}</b> · {{ trial.outcome }}<br><span class="precedent-title">{{ trial.title }}</span>
        </li>
      </ul>
      <p class="precedent-reading">{{ card.reading }}</p>
    </div>
    <p v-for="(card, index) in batchTension" :key="'tension' + index" class="milestone-tension">
      <strong>{{ t('这一批的设计和它要去的地方', 'This batch against where it is going') }}</strong>
      {{ destinationReading(card, !!zh) }}
    </p>
    <div v-for="(card, index) in productionRoutes" :key="'route' + index" class="milestone-route">
      <strong>{{ t('生产路线', 'Production route') }} · {{ zh ? card.label_zh : card.label_en }}</strong>
      <p>{{ zh ? card.why_zh : card.why_en }}</p>
      <!-- The recombinant route draws its construct. This is the chemical route's equivalent,
           and it only appears for that route -- a recombinant run is not placing this order. -->
      <SynthesisDesign v-if="card.synthesis_design" :design="card.synthesis_design" :zh="zh" />
    </div>
    <div v-for="(card, index) in assayConditions" :key="'assay' + index" class="milestone-assay">
      <strong>{{ t('怎么测才不会测错', 'How to test this so the number means something') }}</strong>
      <!-- Why this is here and what it was derived from, before the rows. Without it the card
           arrived after a construct preview with nothing connecting the two, and a researcher
           asked what these conditions even were. -->
      <p v-if="cardContext(card, !!zh)" class="milestone-provenance">{{ cardContext(card, !!zh) }}</p>
      <p class="milestone-gate">{{ cardHeadline(card) }}</p>
      <ul>
        <li v-for="condition in shownConditions(card)" :key="condition.key">
          <button class="assay-summary" :aria-expanded="openAssay === condition.key"
            @click="openAssay = openAssay === condition.key ? '' : condition.key">
            <strong>{{ zh ? condition.topic_zh : condition.topic_en }}</strong>
            <span class="assay-scope">{{ zh ? condition.scope_zh : condition.scope_en }}</span>
            <span class="assay-routine"><i>{{ t('常规做法', 'usual practice') }}</i>{{ zh ? condition.routine_zh : condition.routine_en }}</span>
            <span class="assay-peptide"><i>{{ t('对肽要改成', 'for a peptide') }}</i>{{ zh ? condition.peptide_zh : condition.peptide_en }}</span>
          </button>
          <div v-if="openAssay === condition.key" class="assay-detail">
            <p><i>{{ t('不改会怎样', 'What it costs to leave it') }}</i>{{ zh ? condition.cost_zh : condition.cost_en }}</p>
            <p v-if="zh ? condition.from_context_zh : condition.from_context_en" class="assay-context">
              {{ zh ? condition.from_context_zh : condition.from_context_en }}</p>
            <p class="assay-reference">{{ condition.reference }}</p>
          </div>
        </li>
        <li v-if="hiddenCount(card)" class="assay-more">
          <button class="text-button" @click="allConditions = true">{{ zh ? `还有 ${hiddenCount(card)} 条会让数偏移的条件 · 展开` : `${hiddenCount(card)} more conditions that shift the number · show` }}</button>
        </li>
      </ul>
      <!-- After the rows, not before them. It opens "these conditions are right for a peptide but
           they are not CLSI/EUCAST", and above the list there was nothing for "these" to point at:
           a researcher met a caveat about conditions they had not been shown yet. -->
      <p v-if="zh ? card.comparability_zh : card.comparability_en" class="milestone-comparability">{{ zh ? card.comparability_zh : card.comparability_en }}</p>
    </div>

    <div v-for="(card, index) in screenings" :key="'screen' + index" class="milestone-screen" :class="card.verdict">
      <strong>
        {{ card.verdict === 'some_pass'
          ? proposed(card)
            ? t(`按我提的门槛，${card.passed} / ${card.evaluated} 条通过`, `Against the threshold I proposed, ${card.passed} of ${card.evaluated} pass`)
            : t(`按这个筛选门槛，${card.passed} / ${card.evaluated} 条通过`, `Under this screening gate, ${card.passed} of ${card.evaluated} pass`)
          : card.verdict === 'not_assessable'
            ? unusableModel(card)
              ? t('这条要求判不了：支撑它的模型没有排序能力', 'This requirement cannot be judged: the model behind it cannot rank candidates')
              : t('这条要求缺少对应的预测端点，无法判定', 'This requirement has no computed endpoint to judge it by')
            : proposed(card)
              ? t(`按我提的门槛，${card.evaluated} 条里没有一条通过`, `Against the threshold I proposed, none of ${card.evaluated} pass`)
              : t(`按这个筛选门槛，${card.evaluated} 条里没有一条通过`, `Under this screening gate, none of ${card.evaluated} pass`) }}
      </strong>
      <!-- Ranked above your line is not the same claim as meets your requirement, and the
           headline above says the second one. For a criterion the researcher stated as a
           safety requirement -- low hemolysis, because mice are next -- the distinction is
           the whole thing: these models order a batch, and the card's own footnote says the
           HC50 model cannot rank safety. Both were on the same screen. -->
      <template v-if="!repeatsTheBasis(card, index)">
        <p v-for="claim in safetyClaims(card)" :key="claim.criterion" class="screen-establishes">
          {{ claim.means }}
          <template v-if="claim.what_would_establish_it?.length">
            {{ t('能证明它的是：', 'What would establish it: ') }}{{ claim.what_would_establish_it.join(t('、', ', ')) }}{{ t('。', '.') }}
          </template>
        </p>
      </template>
      <!-- The tool records whether the researcher set this number or the assistant
           tried one, and the card used to say "your requirement" either way. A
           threshold the assistant invented, presented back as the researcher's,
           is the same attribution error the decision controls exist to prevent. -->
      <p v-if="proposed(card) && !repeatsTheBasis(card, index)" class="milestone-proposed">{{ t(
        '这个门槛是我提的，你还没确认。改一个数字或直接说不用，都可以。',
        'I proposed this threshold; you have not agreed to it. Change a number or say you do not want it.') }}</p>
      <p v-if="subset(card) && !repeatsTheBasis(card, index)" class="milestone-proposed">{{ t(
        `只筛了我挑出来的 ${card.evaluated} 条，不是全部 ${batchSize(card)} 条。`,
        `Screened only the ${card.evaluated} I shortlisted, not all ${batchSize(card)}.`) }}</p>
      <p class="milestone-gate">{{ gateText(card.gate) }}</p>
      <!-- A pass/fail on a model that cannot order candidates would describe the
           model, not the batch. Say that, with the number, and say what can be
           checked instead -- otherwise this reads as the tool refusing to work. -->
      <p v-if="unusableModel(card)" class="milestone-unusable">{{ unusableModelText(card) }}</p>
      <p v-if="card.checkable_instead && card.checkable_instead.length" class="milestone-alternatives">
        {{ t('可以改判这些：', 'Can be checked instead: ') }}{{ alternativesText(card) }}
      </p>
      <p v-if="card.verdict === 'some_pass'" class="milestone-ids">{{ card.passing_candidate_ids.join(t('、', ', ')) }}</p>
      <div v-if="card.verdict !== 'not_assessable'" class="milestone-actions">
        <button class="text-button" @click="record(card)">{{ t('把这个门槛记为决策', 'Record this gate as a decision') }}</button>
      </div>
      <template v-else-if="card.verdict === 'none_pass'">
        <p v-if="card.best_selectivity_index != null" class="milestone-note">
          {{ t(`这批 HC50/MIC 最高只有 ${num(card.best_selectivity_index)}。`, `The best HC50/MIC ratio here is ${num(card.best_selectivity_index)}.`) }}
        </p>
        <div v-if="card.closest_candidates?.length" class="table-scroll">
          <table>
            <thead><tr><th>{{ t('最接近的候选', 'Closest') }}</th><th class="numeric">HC50/MIC</th><th class="numeric">MIC µM</th><th>{{ t('差在哪', 'Missed by') }}</th></tr></thead>
            <tbody>
              <tr v-for="row in card.closest_candidates" :key="row.candidate_id">
                <th scope="row">{{ row.candidate_id }}</th>
                <td class="numeric">{{ num(row.selectivity_index) }}</td>
                <td class="numeric">{{ num(row.predicted_mic_um, 1) }}</td>
                <td>{{ Object.keys(row.missed_criteria || {}).map(criterionLabel).join(t('、', ', ')) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <button v-if="card.verdict !== 'some_pass'" class="text-button" @click="reconsider(card)">{{ t('讨论接下来怎么办', 'Discuss what to do next') }} <ArrowUpRight :size="13" /></button>
    </div>

    <CandidateTable
      v-if="sequenceFile"
      :key="sequenceFile + ':' + cards.length"
      :thread-id="threadId"
      :attachment-id="sequenceFile"
      :zh="zh"
      selectable
      @choose="emit('choose', $event)" />

    <button v-for="(card, index) in others" :key="'other' + index" class="milestone-card"
            @click="card.kind === 'document' ? emit('document', card.artifact_id) : card.kind === 'construct' ? emit('sequence', card.item_id) : emit('research', card.item_id)">
      <component :is="card.kind === 'document' ? FileText : card.kind === 'construct' ? Waves : FlaskConical" :size="15" />
      <span>
        <strong>{{ card.title || (card.kind === 'document' ? t('研究文档', 'Research document') : t('已保存分析', 'Saved analysis')) }}</strong>
        <small v-if="card.kind === 'formulation'">{{ t(`${card.publication_views ?? 0} 篇文献 · ${card.candidate_reviews} 条候选兼容性`, `${card.publication_views ?? 0} publications · ${card.candidate_reviews} candidate reviews`) }}</small>
        <!-- A whole-batch review before anyone has chosen is useful and is deliberately not
             gated, but it lands inside the generation turn, under a question asking which
             candidates to carry forward. Read that way it looks like the formulation plan for
             candidates nobody picked, and a researcher said so twice. The stage already draws
             the line -- the use environment counts, the formulation plan waits for a shortlist
             -- and the card is where they meet it first. -->
        <small v-if="card.kind === 'formulation' && card.before_any_shortlist" class="milestone-prescreen">{{
          t('这是挑候选之前的全批摸底，用来帮你挑；制剂方案要等候选定下来再做。',
            'A whole-batch scan made before the shortlist, to inform it. The formulation plan comes after candidates are chosen.') }}</small>
        <small v-else-if="card.kind === 'document' && (card.version ?? 1) > 1">{{ t(`修订到第 ${card.version} 版`, `Revised to version ${card.version}`) }}</small>
        <small v-else-if="card.kind === 'construct'">{{ card.has_sequence ? t('可交互质粒图', 'Interactive plasmid map') : t('构建概念图', 'Construct concept') }}</small>
      </span>
      <ArrowUpRight :size="13" />
    </button>

    <div v-for="(card, index) in documentsWithGaps" :key="'gaps' + index" class="milestone-gaps">
      <strong>{{ scopeNoteOnly(card) ? t('这份交接稿的范围', 'About this handoff') : t('这份交接稿还缺这些', 'Still missing from this handoff') }}</strong>
      <div v-if="missingFormulation(card)" class="milestone-gap-formulation">
        <FlaskConical :size="15" aria-hidden="true" />
        <div>
          <strong>{{ t('还没有决定做成什么剂型', 'No formulation decided yet') }}</strong>
          <p>{{ t('候选序列本身不是能拿去实验的东西。要决定做成什么剂型、用什么载体，并且对照文献确认它在实际使用的环境里扛得住 —— 这一步没有完成，交接稿就还不能照着做。',
                  'A sequence is not yet something a bench can take forward. What it is formulated into, in what carrier, and whether the evidence says that survives the environment it has to work in — until that is settled, the handoff cannot be acted on.') }}</p>
          <button class="text-button" @click="emit('discuss', t(FOLLOW_UPS.formulation[0], FOLLOW_UPS.formulation[1]))">
            {{ t('现在做制剂评审', 'Review the formulation now') }} <ArrowUpRight :size="12" />
          </button>
        </div>
      </div>
      <ul v-if="otherGaps(card).length">
        <li v-for="check in otherGaps(card)" :key="check.code">
          <span>{{ handoffFinding(check, !!zh) }}</span>
          <button v-if="followUp(check.code)" class="text-button" @click="emit('discuss', t(followUp(check.code)![0], followUp(check.code)![1]))">
            {{ t('继续这一项', 'Pick this up') }} <ArrowUpRight :size="12" />
          </button>
        </li>
      </ul>
    </div>
    <template v-if="!live">
      <div v-for="card in documents" :key="'continue-' + card.artifact_id" class="milestone-continue">
        <strong>{{ t('从这份报告继续', 'Continue from this report') }}</strong>
        <p>{{ t('报告已保存。选一个方向放入输入框，发送后继续。', 'Your report is saved. Choose a direction to add to your message, then send it to continue.') }}</p>
        <div class="milestone-actions">
          <button class="quiet" @click="emit('discuss', reportContinuation(card, 'refine', !!zh))">{{ t('细化未决问题', 'Refine open questions') }}</button>
          <button class="quiet" @click="emit('discuss', reportContinuation(card, 'compare', !!zh))">{{ t('比较设计方案', 'Compare design options') }}</button>
          <button class="quiet" @click="emit('discuss', reportContinuation(card, 'validation', !!zh))">{{ t('规划验证', 'Plan validation') }}</button>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.milestones { display: grid; gap: 10px; margin: 12px 0; min-width: 0; }
.milestone-line { display: flex; align-items: baseline; gap: 8px; font-size: 13px; color: var(--secondary); }
.milestone-line small { color: var(--muted); }
.milestone-screen { border: 1px solid var(--line); border-left-width: 3px; border-radius: 0 12px 12px 0; padding: 12px 14px; display: grid; gap: 6px; }
.milestone-screen.none_pass, .milestone-screen.not_assessable { border-left-color: var(--error); }
.milestone-live { display: flex; align-items: flex-start; gap: 8px; margin: 0 0 10px; padding: 8px 11px;
  font-size: 12px; line-height: 1.55; color: var(--text-secondary);
  background: var(--sunken); border-radius: 8px; }
.milestone-live-dot { flex: none; width: 7px; height: 7px; margin-top: 6px; border-radius: 50%;
  background: var(--accent, var(--accent)); }
:root:not([data-pilot-motion='off']) .milestone-live-dot { animation: milestone-live-pulse 1.6s ease-in-out infinite; }
@keyframes milestone-live-pulse { 0%, 100% { opacity: .35; } 50% { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .milestone-live-dot { animation: none; } }
.milestone-unusable { margin: 6px 0 0; font-size: 12px; line-height: 1.55; color: var(--text-secondary); }
.milestone-alternatives { margin: 6px 0 0; font-size: 12px; color: var(--text-secondary); }
.milestone-screen.some_pass { border-left-color: var(--accent); }
.milestone-screen strong { font-size: 13px; }
.milestone-gate { font-size: 12px; color: var(--muted); margin: 0; }
.milestone-proposed { font-size: 12px; color: var(--secondary); margin: 0; }
.milestone-prescreen { display: block; font-size: 11.5px; color: var(--secondary); margin-top: 2px; line-height: 1.45; white-space: normal; }
/* Each row is routine practice -> peptide practice, with the size of the error
   behind a click. "Use RPMI-1640" is advice a reader skips; "MHB gives MICs 3 to
   >20-fold too high" is not, so the cost is what the detail opens on. */
.milestone-assay ul { list-style: none; margin: 6px 0 0; padding: 0; display: grid; gap: 4px; }
.assay-summary { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; width: 100%;
  background: none; border: 0; padding: 4px 0; text-align: left; cursor: pointer; color: inherit; font: inherit; font-size: 12px; }
.assay-summary > strong { min-width: 6em; }
.assay-scope { color: var(--muted); font-size: 12px; border: 1px solid var(--line); border-radius: 999px; padding: 0 6px; }
/* Strikethrough was doing the work of "avoid this", and it reads as "deleted" -- on text that is
   correct information about what routine practice is. Both sides are labelled instead. */
.milestone-provenance { margin: 0 0 6px; font-size: 12px; line-height: 1.65; color: var(--secondary); }
.assay-routine { color: var(--muted); }
.assay-peptide { color: var(--ink); font-weight: 500; }
.assay-summary i { font-style: normal; color: var(--muted); font-size: 12px; text-transform: uppercase;
  letter-spacing: .04em; margin-right: 4px; }
.assay-peptide i { color: var(--secondary); }
.assay-detail { padding: 2px 0 6px 10px; border-left: 2px solid var(--line); margin-left: 2px; }
.assay-detail p { margin: 0 0 3px; font-size: 12px; line-height: 1.6; color: var(--secondary); }
.assay-detail i { font-style: normal; color: var(--muted); font-size: 12px; margin-right: 6px; }
.assay-context { color: var(--ink) !important; }
.assay-reference { font-size: 12px; color: var(--muted) !important; }
.milestone-ids, .milestone-note { font-size: 13px; margin: 0; }
.milestone-actions { display: flex; flex-wrap: wrap; gap: 14px; }
.milestone-screen table { border-collapse: collapse; width: 100%; min-width: max-content; font-size: 12px; }
.milestone-screen th, .milestone-screen td { text-align: left; padding: 5px 10px 5px 0; border-bottom: 1px solid var(--line); }
.milestone-screen thead th { color: var(--muted); font-weight: 500; font-size: 12px; white-space: nowrap; }
.milestone-screen tbody tr:last-child th, .milestone-screen tbody tr:last-child td { border-bottom: none; }
.numeric { text-align: right; font-variant-numeric: tabular-nums; }
.table-scroll { overflow-x: auto; }
.milestone-card { display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; background: none; cursor: pointer; }
.milestone-card:hover { background: var(--hover); }
.milestone-card span { flex: 1; min-width: 0; display: grid; gap: 2px; }
.milestone-card strong { font-size: 13px; font-weight: 500; }
.milestone-card small { color: var(--muted); font-size: 12px; }
.milestone-gaps { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
.milestone-gaps strong { font-size: 13px; }
.milestone-continue { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
.milestone-continue strong { font-size: 13px; }
.milestone-continue p { font-size: 12px; line-height: 1.6; color: var(--secondary); margin: 6px 0 12px; }
.milestone-continue .milestone-actions { gap: 8px; }
.milestone-continue button { font-size: 12px; white-space: normal; }
/* The one gap that is not a missing field. Accent rule, not a filled panel: it has to
   read as the most important thing in the block without turning into an alarm. */
.milestone-gap-formulation { display: flex; gap: 10px; margin-top: 10px; padding: 11px 12px;
  border-left: 2px solid var(--accent); background: var(--accent-soft); border-radius: 0 8px 8px 0; }
.milestone-gap-formulation > svg { color: var(--accent); margin-top: 2px; }
.milestone-gap-formulation strong { display: block; font-size: 13px; color: var(--ink); }
.milestone-gap-formulation p { margin: 5px 0 0; font-size: 12px; line-height: 1.75; color: var(--secondary); }
.milestone-gap-formulation .text-button { margin-top: 8px; }
.milestone-gaps ul { margin: 10px 0 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.milestone-gaps li { display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; font-size: 12px; color: var(--secondary); }
.milestone-gaps li span { flex: 1; min-width: 180px; }
.milestone-gaps .text-button { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; white-space: nowrap; }
</style>
