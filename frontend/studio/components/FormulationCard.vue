<script setup lang="ts">
/**
 * The formulation review, as a researcher reads it.
 *
 * What this replaces showed six category labels per candidate -- solubility
 * "reasonable for review", everything else "not assessed", release fit "surface
 * retention or release must be defined" -- identical for every candidate in the
 * batch, because three of those axes were derived from the application type and
 * never looked at the peptide. A researcher's verdict on it was that it gave no
 * advice at all, which was correct.
 *
 * The order here is the order the question is actually asked in. First: has
 * anyone done this, with what, and what did they report -- because that is what
 * removes attempts from a schedule. Then what the peptides meet, with the
 * measured numbers. Then each candidate's own exposure, with the experiment that
 * would settle each axis. The batch recommendation sits with the matrix it is
 * about, never floating free of it.
 */
import { computed, ref } from 'vue';
import { FlaskConical, ArrowUpRight, ChevronDown } from './icons';

type Row = Record<string, any>;
const props = defineProps<{ item: Row; zh?: boolean }>();
const emit = defineEmits<{ open: [id: string]; source: [id: string]; discuss: [text: string] }>();
const t = (cn: string, en: string) => (props.zh ? cn : en);

// Which environment this is was read out of the researcher's own words, and reading
// can be wrong. Getting it wrong is cheap to fix now and expensive later, because the
// whole formulation and experiment branch stands on it -- so the card says what it
// assumed and offers the correction, instead of blocking on a question first. Picking
// one writes the correction into the composer; nothing is sent until they send it.
const showEnvironments = ref(false);
const environments = computed<Row[]>(() => (props.item.environment_choices || [])
  .filter((row: Row) => !matrices.value.some(m => m.key === row.key)));
function correctEnvironment(row: Row) {
  showEnvironments.value = false;
  emit('discuss', props.zh
    ? `使用环境不是${matrices.value.map(m => m.name_zh).join(' / ')}，应该按${row.name_zh}来。请用这个基质重做制剂评审。`
    : `The use environment is not ${matrices.value.map(m => m.name_en).join(' / ')}; it is ${row.name_en}. Please redo the formulation review against that matrix.`);
}

const precedent = computed<Row>(() => props.item.precedent || {});
const matrices = computed<Row[]>(() => props.item.matrices || []);
const exposure = computed<Row[]>(() => props.item.exposure || []);
// Older reviews were saved before any of this existed. Their cards keep working
// rather than rendering an empty shell.
const legacyOnly = computed(() => !exposure.value.length && !matrices.value.length && !precedent.value.matched);

const openMatrix = ref('');
const openPaper = ref('');
const openCandidate = ref('');
const showConditions = ref('');
const toggle = (current: string, value: string) => (current === value ? '' : value);

const verdictLabel = (verdict: string) => {
  const table: Row = props.zh
    ? { elevated: '本批最高', moderate: '居中', lower: '本批最低', applies_to_all: '全批适用', not_enough_data: '不足以比较' }
    : { elevated: 'highest here', moderate: 'middle', lower: 'lowest here', applies_to_all: 'applies to all', not_enough_data: 'not comparable' };
  return table[verdict] || verdict;
};
// Every axis backend/amp/formulation/literature_expander.py can tag a record with. Eight of
// the sixteen were here, and the fallback below is `concern.replace(/_/g, ' ')` -- which
// reads as English and looks deliberate, so one column of a Chinese card came out
// 释放 · 基质结合 · 表面吸附 · 稳定性 · carrier compatibility · biofilm context, and nothing
// went red. tests/formulation/test_every_rendered_facet_has_a_chinese_label.py now requires
// this table, the English one, and the Python vocabulary to hold exactly the same keys.
const concernLabel = (concern: string) => {
  const table: Row = props.zh
    ? { aggregation: '聚集', bioavailability_or_local_exposure: '生物利用度与局部暴露',
        biofilm_context: '生物膜环境', carrier_compatibility: '载体相容性',
        cytotoxicity_context: '细胞毒性环境', hemolysis_context: '溶血环境',
        matrix_binding: '基质结合', pH_context: 'pH', protease_context: '蛋白酶',
        release_profile: '释放', salt_context: '盐条件', serum_context: '血清',
        solubility: '溶解性', stability_context: '稳定性', surface_adsorption: '表面吸附',
        toxicity_context: '毒性环境' }
    : { aggregation: 'aggregation', bioavailability_or_local_exposure: 'bioavailability or local exposure',
        biofilm_context: 'biofilm context', carrier_compatibility: 'carrier compatibility',
        cytotoxicity_context: 'cytotoxicity context', hemolysis_context: 'hemolysis context',
        matrix_binding: 'matrix binding', pH_context: 'pH', protease_context: 'protease',
        release_profile: 'release', salt_context: 'salt context', serum_context: 'serum',
        solubility: 'solubility', stability_context: 'stability', surface_adsorption: 'surface adsorption',
        toxicity_context: 'toxicity context' };
  return table[concern] || concern.replace(/_/g, ' ');
};
const text = (row: Row, key: string) => (props.zh ? row[key + '_zh'] : row[key + '_en']) || row[key + '_en'] || '';
// One copy per matrix: these are identical across candidates by construction.
const sharedFindings = (block: Row) => {
  const seen = new Set<string>();
  const shared: Row[] = [];
  for (const candidate of block.candidates || [])
    for (const finding of candidate.findings || [])
      if (finding.applies_to_all && !seen.has(finding.axis)) { seen.add(finding.axis); shared.push(finding); }
  return shared;
};
const paperLink = (record: Row) =>
  record.doi ? `https://doi.org/${record.doi}` : record.pmid ? `https://pubmed.ncbi.nlm.nih.gov/${record.pmid}/` : record.url || '';
</script>

<template>
  <section class="formulation-card">
    <button class="key-card-head" @click="emit('open', item.id)">
      <FlaskConical :size="15" />
      <span>{{ t('制剂与使用环境', 'Formulation and use environment') }}<small>{{ item.title }}</small></span>
      <ArrowUpRight :size="13" />
    </button>

    <!-- 1 · What has already been tried, and what it reported. -->
    <div v-if="precedent.matched" class="formulation-block">
      <h4>{{ t('这条路别人怎么走的', 'What has been tried here') }}</h4>
      <!-- The reading first. This used to open with eight abstracts and leave
           the reduction to the reader, which is the work the card exists to do. -->
      <p v-if="text(precedent, 'digest')" class="precedent-digest">{{ text(precedent, 'digest') }}</p>

      <!-- Then the same few fields from every paper, so they can be compared down
           a column instead of read as eight paragraphs. -->
      <div v-if="(precedent.closest || []).length" class="precedent-table">
        <table>
          <thead>
            <tr>
              <th>{{ t('研究', 'Study') }}</th>
              <th>{{ t('用的什么', 'What they used') }}</th>
              <th>{{ t('处理的问题', 'What it handles') }}</th>
              <th class="precedent-reports">{{ t('报告', 'Reports') }}</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="record in precedent.closest" :key="record.evidence_id">
              <tr>
                <td>
                  <button class="precedent-title" @click="openPaper = openPaper === record.evidence_id ? '' : record.evidence_id">
                    {{ record.title }}
                  </button>
                  <small v-if="record.year"> {{ record.year }}</small>
                  <small v-if="!record.same_environment" class="precedent-tag">{{ t('别的场景', 'elsewhere') }}</small>
                </td>
                <td>{{ (record.carriers || []).slice(0, 3).join(' · ') || '—' }}</td>
                <td>{{ (record.concerns || []).slice(0, 2).map(concernLabel).join(' · ') || '—' }}</td>
                <td class="precedent-reports">
                  <span v-if="record.reports_activity_after_formulation" class="precedent-tag precedent-tag--outcome">{{ t('制剂后活性', 'post-formulation activity') }}</span>
                  <span v-else class="precedent-muted">{{ t('仅题录', 'metadata only') }}</span>
                </td>
              </tr>
              <tr v-if="openPaper === record.evidence_id" class="precedent-open">
                <td colspan="4">
                  <p v-if="text(record, 'summary')" class="precedent-summary">{{ text(record, 'summary') }}</p>
                  <p v-if="record.snippet" class="precedent-snippet">{{ record.snippet }}</p>
                  <p class="precedent-actions">
                    <a v-if="paperLink(record)" :href="paperLink(record)" target="_blank" rel="noopener noreferrer">{{ t('打开原文', 'Open the paper') }} ↗</a>
                    <button v-if="record.source_id" class="text-button" @click="emit('source', record.source_id)">{{ t('看已保存的原文段落', 'Read the saved passage') }}</button>
                    <span v-else class="precedent-muted">{{ t('本条只有题录与摘要首句，没有保存的原文段落', 'Title and abstract opening only; no saved passage for this one') }}</span>
                  </p>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <p class="formulation-note">{{ text(precedent, 'coverage_note') }}</p>
    </div>

    <!-- 2 · What the peptide actually meets there, in measured numbers. -->
    <!-- Saline stands in when nothing in the request matched a modelled environment,
         and the card used to present it as the researcher's own: a dairy vet asking
         about an intramammary infusion read "使用环境：生理盐水 / 缓冲液（体外）".
         Saline is a fair in-vitro baseline; it is not their milk. -->
    <p v-if="item.environment_inferred && matrices.length" class="formulation-inferred">
      {{ t('我按', 'Read as') }}<strong>{{ matrices.map(m => zh ? m.name_zh : m.name_en).join(' / ') }}</strong>{{ t('来算的，这是从你自己的描述里读出来的。', ' from your own description.') }}
      <button class="text-button" @click="showEnvironments = !showEnvironments">{{ showEnvironments ? t('收起', 'Close') : t('不对，换一个', 'Not right — change it') }}</button>
      <span v-if="showEnvironments" class="formulation-environments">
        <button v-for="row in environments" :key="row.key" class="text-button" @click="correctEnvironment(row)">{{ zh ? row.name_zh : row.name_en }}</button>
      </span>
    </p>
    <p v-if="item.environment_recognised === false" class="formulation-substitute">
      {{ t('你描述的使用环境还没有被建模，下面用体外生理盐水/缓冲液作为基线替代。它可以比较候选之间的相对暴露，但不代表你实际的基质（例如牛奶里的脂肪分配和酪蛋白结合）。',
            'The use environment you described is not modelled yet; the baseline below is in-vitro saline/buffer. It compares candidates against each other, but it does not represent your actual matrix.') }}
    </p>
    <div v-for="matrix in matrices" :key="matrix.key" class="formulation-block">
      <h4>
        {{ t('使用环境：', 'Use environment: ') }}{{ zh ? matrix.name_zh : matrix.name_en }}
        <button class="text-button" @click="showConditions = toggle(showConditions, matrix.key)">
          {{ showConditions === matrix.key ? t('收起条件', 'Hide conditions') : t('看实测条件', 'Measured conditions') }}
          <ChevronDown :size="12" :class="{ rotated: showConditions === matrix.key }" />
        </button>
      </h4>
      <dl v-if="showConditions === matrix.key" class="matrix-conditions">
        <template v-for="condition in matrix.conditions" :key="condition.name_en">
          <dt>{{ zh ? condition.name_zh : condition.name_en }}</dt>
          <dd>{{ (zh && condition.value_zh) || condition.value }}<i>{{ condition.source }}</i></dd>
        </template>
      </dl>
      <p v-if="text(matrix, 'notes')" class="formulation-note">{{ text(matrix, 'notes') }}</p>
    </div>

    <!-- 3 · Each candidate's own exposure, and the recommendation for this matrix. -->
    <div v-for="block in exposure" :key="block.matrix_key" class="formulation-block">
      <h4>{{ zh ? `这批候选在${block.matrix_name_zh}里的暴露` : `These candidates in ${block.matrix_name_en}` }}</h4>
      <p v-if="block.recommendation && text(block.recommendation, 'reason')" class="formulation-recommendation">
        {{ text(block.recommendation, 'reason') }}
      </p>
      <!-- Findings that apply to every candidate are the most reliable statements
           on the card and belong to the matrix, not to a peptide. Filtered out of
           the per-candidate chips, "这个配方里已经有一个聚阳离子了" -- the whole
           necessity question -- was visible only to someone who expanded a row. -->
      <div v-for="shared in sharedFindings(block)" :key="shared.axis" class="formulation-shared">
        <strong>{{ zh ? shared.title_zh : shared.title_en }}</strong>
        <small>{{ t('对这批每一条都一样', 'the same for every candidate here') }}</small>
        <p>{{ text(shared, 'why_here') }}</p>
        <p class="finding-line"><i>{{ t('怎么办', 'What to do') }}</i>{{ text(shared, 'what_to_do') }}</p>
        <p class="finding-line"><i>{{ t('怎么验', 'How to test it') }}</i>{{ text(shared, 'how_to_test') }}</p>
        <p v-if="shared.reference" class="finding-reference">{{ shared.reference }}</p>
      </div>
      <ul class="exposure-list">
        <li v-for="candidate in block.candidates" :key="candidate.candidate_id">
          <button class="exposure-summary" :aria-expanded="openCandidate === block.matrix_key + candidate.candidate_id"
            @click="openCandidate = toggle(openCandidate, block.matrix_key + candidate.candidate_id)">
            <strong>{{ candidate.candidate_id }}</strong>
            <span class="exposure-chips">
              <span v-for="finding in candidate.findings.filter((f: Row) => !f.applies_to_all)" :key="finding.axis"
                :class="'chip chip--' + finding.verdict">{{ zh ? finding.title_zh : finding.title_en
                }}<i>{{ verdictLabel(finding.verdict) }}</i></span>
            </span>
            <span class="exposure-more">{{ openCandidate === block.matrix_key + candidate.candidate_id ? t('收起', 'Less') : t('展开', 'More') }}</span>
          </button>
          <div v-if="openCandidate === block.matrix_key + candidate.candidate_id" class="exposure-detail">
            <article v-for="finding in candidate.findings" :key="finding.axis">
              <h5>
                {{ zh ? finding.title_zh : finding.title_en }}
                <small :class="'chip chip--' + finding.verdict">{{ verdictLabel(finding.verdict) }}<template
                  v-if="finding.rank_in_batch"> · {{ t('本批第', 'rank') }} {{ finding.rank_in_batch }}/{{ finding.batch_size }}</template></small>
              </h5>
              <p v-if="text(finding, 'driver')" class="finding-driver">{{ text(finding, 'driver') }}</p>
              <p class="finding-line"><i>{{ t('为什么在这里重要', 'Why it matters here') }}</i>{{ text(finding, 'why_here') }}</p>
              <p class="finding-line"><i>{{ t('怎么办', 'What to do') }}</i>{{ text(finding, 'what_to_do') }}</p>
              <p class="finding-line"><i>{{ t('怎么验', 'How to test it') }}</i>{{ text(finding, 'how_to_test') }}</p>
              <p v-if="finding.reference" class="finding-reference">{{ finding.reference }}</p>
            </article>
            <p v-if="(candidate.missing_descriptors || []).length" class="formulation-note">
              {{ t('缺少的指标：', 'Missing descriptors: ') }}{{ candidate.missing_descriptors.join(', ') }}
            </p>
          </div>
        </li>
      </ul>
    </div>

    <!-- Reviews saved before this existed keep rendering what they have. -->
    <div v-if="legacyOnly && (item.assessments || []).length" class="formulation-block">
      <p v-for="a in item.assessments" :key="a.candidate_id" class="formulation-note">
        <strong>{{ a.candidate_id }}</strong> · {{ a.rationale_summary }}
      </p>
    </div>

    <p class="key-card-footnote">{{ t(
      `基于 ${item.source_count} 个来源的启发式综述。这是设计阶段的失效模式排查与实验建议，不是制剂性能预测；排序只在本批候选之间成立。`,
      `Heuristic review across ${item.source_count} sources. This is design-stage failure-mode triage and assay suggestion, not a prediction of formulation performance; any ordering holds only within this batch.`) }}</p>
  </section>
</template>

<style scoped>
.formulation-inferred { margin: 8px 0 0; font-size: 13px; line-height: 1.6; color: var(--muted); }
.formulation-inferred strong { color: var(--ink, var(--accent-deep)); }
.formulation-inferred .text-button { margin-left: 6px; }
.formulation-environments { display: flex; flex-wrap: wrap; gap: 4px 10px; margin-top: 6px; width: 100%; }
.formulation-substitute { margin: 8px 0 0; padding: 8px 10px; border-radius: 8px; background: var(--warn-soft); color: var(--muted); font-size: 13px; line-height: 1.5; }
.formulation-block { border-top: 1px solid var(--line); padding: 10px 0 2px; }
.formulation-block h4 { margin: 0 0 6px; font-size: 12px; font-weight: 600; display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; }
.formulation-block h4 .text-button { font-size: 12px; font-weight: 400; display: inline-flex; align-items: center; gap: 3px; }
.rotated { transform: rotate(180deg); }
.formulation-counts { margin: 0 0 6px; font-size: 12px; }
.formulation-routes { margin: 0 0 6px; font-size: 12px; color: var(--secondary); display: flex; flex-wrap: wrap; gap: 4px 10px; }
.formulation-routes span { white-space: nowrap; }
.formulation-routes i { font-style: normal; color: var(--muted); font-variant-numeric: tabular-nums; }
.precedent-digest { margin: 0 0 8px; font-size: 13px; line-height: 1.7; }
.precedent-table { overflow-x: auto; margin: 0 0 6px; }
.precedent-table table { border-collapse: collapse; width: 100%; font-size: 12px; }
.precedent-table th { text-align: left; font-weight: 500; color: var(--muted); font-size: 12px;
  padding: 3px 10px 3px 0; border-bottom: 1px solid var(--line); white-space: nowrap; }
.precedent-table td { padding: 5px 10px 5px 0; border-bottom: 1px solid var(--line); vertical-align: top; }
.precedent-title { background: none; border: 0; padding: 0; text-align: left; font: inherit;
  color: var(--accent); cursor: pointer; }
.precedent-title:hover { text-decoration: underline; }
.precedent-muted { color: var(--muted); }
/* "按载体入库" wrapped to three lines of two characters in a column sized by the
   header. The report column carries a short tag and never wraps. */
.precedent-reports { white-space: nowrap; width: 1%; }
.precedent-summary { margin: 0 0 4px; font-size: 12px; line-height: 1.6; }
.precedent-open > td { padding-bottom: 10px; }
.precedent-actions { display: flex; flex-wrap: wrap; gap: 4px 14px; margin: 4px 0 0; font-size: 12px; align-items: baseline; }
.precedent-actions a { color: var(--accent); text-decoration: none; }
.precedent-actions a:hover { text-decoration: underline; }
.precedent-list { list-style: none; margin: 4px 0 6px; padding: 0; display: grid; gap: 8px; }
.precedent-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px; font-size: 12px; }
.precedent-head a { color: var(--accent); text-decoration: none; }
.precedent-head a:hover { text-decoration: underline; }
.precedent-head small { color: var(--muted); font-size: 12px; }
.precedent-tag { border: 1px solid var(--line); border-radius: 999px; padding: 0 6px; }
/* Colour repeats a label that is already in words, never replaces it. */
.precedent-tag--outcome { border-color: var(--ok); color: var(--ok); }
.precedent-snippet { margin: 2px 0 0; font-size: 12px; color: var(--secondary); line-height: 1.55; }
.precedent-carriers { margin: 2px 0 0; font-size: 12px; color: var(--muted); }
.matrix-conditions { display: grid; grid-template-columns: auto 1fr; gap: 3px 14px; margin: 0 0 8px; font-size: 12px; }
.matrix-conditions dt { color: var(--muted); }
.matrix-conditions dd { margin: 0; font-variant-numeric: tabular-nums; }
.matrix-conditions dd i { display: block; font-style: normal; font-size: 12px; color: var(--muted); }
/* A rule, not a wash. Both of these filled their whole area with accent-soft, and a finding
   runs to six or seven lines -- so a passage the reader has to actually read arrived as a
   solid panel of colour, and two of them stacked turned the conversation purple. The rule
   down the left says the same thing, that this is the software's own judgement rather than
   a measurement, and says it beside the text instead of underneath it. */
.formulation-recommendation { margin: 0 0 10px; font-size: 12px; line-height: 1.6;
  padding: 2px 0 2px 12px; border-left: 2px solid var(--accent); }
.formulation-shared { border-left: 2px solid var(--accent);
  padding: 2px 0 2px 12px; margin: 0 0 10px; }
.formulation-shared strong { font-size: 12px; }
.formulation-shared small { color: var(--muted); font-size: 12px; margin-left: 6px; }
.formulation-shared p { margin: 3px 0 0; font-size: 12px; line-height: 1.6; color: var(--secondary); }
.exposure-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
/* An expandable row, which is what it is, rather than a bordered box inside a bordered box
   inside a bordered box. It shows it can be opened by taking a ground when pointed at, which
   is how every other expandable row here says the same thing. */
.exposure-summary { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; width: 100%;
  background: none; border: 0; border-radius: var(--radius); padding: 7px 10px; text-align: left;
  cursor: pointer; color: inherit; font: inherit;
  transition: background-color .15s var(--ease); }
.exposure-summary:hover { background: var(--hover); }
.exposure-summary:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.exposure-summary strong { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
.exposure-chips { display: flex; flex-wrap: wrap; gap: 4px; }
.exposure-more { margin-left: auto; font-size: 12px; color: var(--accent); }
/* The axis is a label and the verdict is the finding, so only the verdict takes colour.
   Painting the whole chip -- border and text together -- turned a position within this batch
   into something that read as an error, and four of them side by side read as an alarm. */
/* A ground, not a border. Outlines stack: four outlined chips inside an outlined row inside
   an outlined card inside an outlined table is five edges competing for the same eye. A
   filled chip separates the axes just as well and draws no line at all. */
.chip { font-size: 12px; border-radius: 999px; padding: 2px 9px;
        background: var(--sunken); color: var(--secondary); }
.chip i { font-style: normal; margin-left: 5px; color: var(--faint); }
.chip--elevated i { color: var(--stop); }
.chip--lower i { color: var(--ok); }
.exposure-detail { padding: 6px 2px 2px 10px; display: grid; gap: 10px; }
.exposure-detail h5 { margin: 0 0 3px; font-size: 12px; font-weight: 600; display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
.finding-driver { margin: 0 0 4px; font-size: 12px; font-variant-numeric: tabular-nums; }
.finding-line { margin: 0 0 3px; font-size: 12px; line-height: 1.6; color: var(--secondary); }
.finding-line i { font-style: normal; color: var(--muted); font-size: 12px; margin-right: 6px; }
.finding-reference { margin: 2px 0 0; font-size: 12px; color: var(--muted); }
.formulation-note { margin: 4px 0 0; font-size: 12px; color: var(--muted); line-height: 1.6; }
.key-card-footnote { margin: 8px 0 0; font-size: 12px; color: var(--muted); line-height: 1.6; }
@media (max-width: 560px) { .matrix-conditions { grid-template-columns: 1fr; } }
</style>
