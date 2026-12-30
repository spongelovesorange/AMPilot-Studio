<script setup lang="ts">
/**
 * The peptide table a researcher reads in the conversation.
 *
 * Complete sequences never enter the model's context, so the assistant could only
 * ever answer with IDs and lengths and a link to a CSV -- and the file preview
 * showed the first twenty rows, which did not include most of the recommended
 * candidates. The letters someone needs in order to send a synthesis quote were
 * effectively unreachable. This component fetches them from the researcher's own
 * verified file and puts them where the recommendation is, beside the endpoints
 * that justify it.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { Download, Copy, Check } from './icons';
import { hc50ModelNote } from '../lib/model-attribution.ts';

const props = defineProps<{ threadId: string; attachmentId: string; candidateIds?: string[]; label?: string; zh?: boolean; selectable?: boolean }>();
// Which peptides get synthesised is the researcher's decision, and until now the only way to
// record it was typing AMP-68b710-005 by hand. They pick here instead, and the IDs travel to
// the answer that carries them.
const emit = defineEmits<{ choose: [ids: string[]] }>();
const picked = ref<string[]>([]);
const isPicked = (id: string) => picked.value.includes(id);
function pick(id: string) {
  picked.value = isPicked(id) ? picked.value.filter(one => one !== id) : [...picked.value, id];
}
const t = (cn: string, en: string) => (props.zh ? cn : en);

type Metric = { name: string; value: any; unit: string; basis: string; note: string; subject?: string };
type Axis = { axis: string; title: string; metrics: Metric[] };
type Row = {
  candidate_id: string; sequence: string; length: number;
  net_charge?: number; predicted_mic_um?: number; predicted_hc50_um?: number;
  selectivity_index?: number; liabilities?: string[]; control_status?: string | null;
  axes?: Axis[];
};
const packet = ref<any>(null), error = ref(''), busy = ref(false), copied = ref('');
let controller: AbortController | undefined, copiedTimer: ReturnType<typeof setTimeout> | undefined;

async function load() {
  controller?.abort();
  const current = new AbortController(); controller = current;
  packet.value = null; error.value = ''; busy.value = true;
  const timer = setTimeout(() => current.abort(), 20000);
  try {
    const query = props.candidateIds?.length ? `?candidate_ids=${encodeURIComponent(props.candidateIds.join(','))}` : '';
    const response = await fetch(`/api/studio/threads/${props.threadId}/files/${props.attachmentId}/peptides${query}`, { signal: current.signal });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || t('无法读取已保存的序列。', 'Could not read the saved sequences.'));
    if (controller === current) packet.value = body;
  } catch (e: any) {
    if (controller === current) error.value = current.signal.aborted ? t('读取序列超时，请重试。', 'Reading the sequences timed out. Please retry.') : e.message;
  } finally { clearTimeout(timer); if (controller === current) busy.value = false; }
}
watch([() => props.threadId, () => props.attachmentId, () => (props.candidateIds || []).join(',')], load, { immediate: true });
onBeforeUnmount(() => { controller?.abort(); controller = undefined; clearTimeout(copiedTimer); });

const rows = computed<Row[]>(() => packet.value?.rows || []);
const hasEndpoints = computed(() => rows.value.some(row => row.predicted_mic_um != null || row.selectivity_index != null));

// Look up one metric inside the axis packet.
const metricOf = (row: Row, axis: string, name: string) =>
  (row.axes || []).find(entry => entry.axis === axis)?.metrics.find(entry => entry.name === name);
const distribution = computed(() => packet.value?.selectivity_distribution || null);
// Say it once, at the top, in the researcher's own terms: under the only
// estimates available nothing here separates killing bacteria from lysing
// red cells. A per-row colour alone is easy to scroll past.
const marginWarning = computed(() => {
  const spread = distribution.value;
  // Do not name a threshold the researcher did not set. This used to announce
  // that nothing reached 2 while the screening card beside it was checking the
  // stated requirement of 4 -- two different bars for the same batch. Below 1 is
  // the one statement that needs no threshold: lysis is expected before killing.
  if (!spread || !hasEndpoints.value || spread.best == null || spread.at_or_above_1 > 0) return '';
  return t(
    `这批预测 HC50/MIC 最高 ${spread.best}，全部低于 1。按当前模型，它们在杀菌浓度之前就可能溶血。`,
    `The highest predicted HC50/MIC here is ${spread.best}, and all of them are below 1. Under these models they are expected to lyse red cells at or below their antibacterial concentration.`);
});
const modelNote = computed(() => {
  const quality = packet.value?.endpoint_model_quality?.hc50;
  if (!quality || !hasEndpoints.value) return '';
  return hc50ModelNote(quality, props.zh);
});

// Predicted MIC is the least transferable number here -- medium, inoculum, plate
// material and reading rule all change it -- so the expanded view shows every
// computed axis and states how each number was obtained.
const AXIS_TITLES: Record<string, [string, string]> = {
  identity: ['\u8eab\u4efd\u4e0e\u5206\u5b50\u91cf', 'Identity and size'],
  charge: ['\u7535\u8377', 'Charge'],
  amphipathicity: ['\u758f\u6c34\u6027\u4e0e\u4e24\u4eb2\u6027', 'Hydrophobicity and amphipathicity'],
  structure: ['\u4e8c\u7ea7\u7ed3\u6784\u503e\u5411', 'Structure propensity'],
  handling: ['\u53ef\u5236\u5907\u6027\u4e0e\u64cd\u4f5c', 'Manufacturability and handling'],
  liabilities: ['\u7a33\u5b9a\u6027\u9690\u60a3', 'Stability liabilities'],
  endpoints: ['\u6a21\u578b\u7aef\u70b9\u4e0e\u6bd4\u503c', 'Model endpoints and ratios'],
  novelty: ['\u6570\u636e\u5e93\u65b0\u9896\u5ea6', 'Database novelty'],
};
const BASIS_LABELS: Record<string, [string, string]> = {
  exact: ['\u7cbe\u786e\u8ba1\u6570', 'exact'],
  calculated: ['\u516c\u5f0f\u8ba1\u7b97', 'calculated'],
  heuristic: ['\u542f\u53d1\u5f0f', 'heuristic'],
  predicted: ['\u6a21\u578b\u9884\u6d4b', 'predicted'],
  // The easiest label here to misread as "measured on this peptide".
  measured_on_a_related_peptide: ['别的肽上实测', 'measured on another peptide'],
};
const axisTitle = (axis: Axis) => (AXIS_TITLES[axis.axis] ? t(AXIS_TITLES[axis.axis][0], AXIS_TITLES[axis.axis][1]) : axis.title);
const basisLabel = (basis: string) => (BASIS_LABELS[basis] ? t(BASIS_LABELS[basis][0], BASIS_LABELS[basis][1]) : basis);
const show = (value: any) => (typeof value === 'boolean' ? (value ? t('\u662f', 'yes') : t('\u5426', 'no')) : String(value));
// A long text value (a liability list, a neighbour name) cannot share a row with
// its label without colliding; give it the full width instead.
const wide = (entry: Metric) => typeof entry.value === 'string' && entry.value.length > 22;
// Collapsed by default, because sixteen full cards is a page of scrolling before
// the answer that refers to them. The collapsed line still carries the sequence and
// the four numbers a designer checks, so it can be skipped or opened on sight --
// a summary that does not say enough to decide breaks the whole pattern.
// 0.72 is this codebase's own watch line for the aggregation proxy
// (sequence_utils raises `aggregation_watch` there), and the hemolysis study puts
// aggregation propensity first among its variables -- so the collapsed line says
// when a candidate is over it instead of leaving a bare 0-1 number to interpret.
const AGGREGATION_WATCH = 0.72;
const aggregation = (row: Row) => metricOf(row, 'handling', 'aggregation_descriptor');
const overWatch = (row: Row) => {
  const value = aggregation(row)?.value;
  return typeof value === 'number' && value >= AGGREGATION_WATCH;
};
const openIds = ref(new Set<string>());
const isOpen = (row: Row) => openIds.value.has(row.candidate_id);
const toggle = (row: Row) => {
  const next = new Set(openIds.value);
  next.has(row.candidate_id) ? next.delete(row.candidate_id) : next.add(row.candidate_id);
  openIds.value = next;
};
const allOpen = computed(() => rows.value.length > 0 && rows.value.every(isOpen));
const toggleAll = () => { openIds.value = allOpen.value ? new Set() : new Set(rows.value.map(r => r.candidate_id)); };
// The ones the answer beside this is actually talking about open themselves --
// but only while that picks some of the list out of the rest. When the table has
// been filtered down to exactly the candidates the answer names, opening all of
// them just restores the wall of cards this replaced, and the fold is pointing at
// nothing. Above three, "open the ones it named" is expand-all by another name.
const AUTO_OPEN_LIMIT = 3;
watch(rows, list => {
  const discussed = (props.candidateIds || []).filter(id => list.some(r => r.candidate_id === id));
  const singles_out = discussed.length < list.length && discussed.length <= AUTO_OPEN_LIMIT;
  openIds.value = new Set(singles_out ? discussed : []);
});
const shortName = (name: string) => name.replaceAll('_', ' ');
// Kept apart from the predictions: a number measured on a related peptide is real
// data about a different molecule, which is neither this peptide's measurement nor
// a model's guess about it.
const neighbourOf = (row: Row) =>
  (row.axes || []).find(a => a.axis === 'neighbour_evidence')?.metrics.filter(m => m.value != null) || [];
// The band above already gives each neighbour its own line with the peptide it was
// measured on; repeating it inside the grid squeezed that attribution into a label
// column and wrapped it over three lines.
const detailAxes = (row: Row) => (row.axes || []).filter(a => a.axis !== 'neighbour_evidence');
const expandable = computed(() => Math.max(...rows.value.map(row => (row.axes || []).reduce((n, a) => n + a.metrics.length, 0)), 0));

function band(value?: number) {
  if (value == null) return '';
  if (value < 1) return 'risk';
  if (value < 2) return 'caution';
  return 'clear';
}
// Metric values arrive untyped from the packet, so a non-numeric one is shown as
// itself rather than swallowed as an em dash.
const num = (value?: any, digits = 1) => (typeof value === 'number' ? value.toFixed(digits) : value == null ? '—' : String(value));

function flash(key: string) {
  copied.value = key; clearTimeout(copiedTimer);
  copiedTimer = setTimeout(() => { copied.value = ''; }, 2000);
}
async function write(text: string, key: string) {
  try { await navigator.clipboard.writeText(text); flash(key); }
  catch { flash('failed'); }
}
const copyRow = (row: Row) => write(row.sequence, row.candidate_id);
// What a synthesis quote actually needs: one identifier and one sequence per line.
const copyOrderList = () => write(rows.value.map(row => `${row.candidate_id}\t${row.sequence}`).join('\n'), 'order');
const copyFasta = () => write(rows.value.map(row => `>${row.candidate_id}\n${row.sequence}`).join('\n'), 'fasta');

function download() {
  const text = rows.value.map(row => `>${row.candidate_id}\n${row.sequence}\n`).join('');
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
  const link = document.createElement('a');
  link.href = url; link.download = `${props.attachmentId}-candidates.fasta`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
</script>

<template>
  <section class="candidate-table" :aria-label="label || t('候选肽序列', 'Candidate peptide sequences')">
    <header>
      <div>
        <strong>{{ label || t('候选肽序列', 'Candidate peptide sequences') }}</strong>
        <small v-if="rows.length">{{ t(`${rows.length} 条 · 逐条读自已保存的候选文件 · 展开候选可看全部 ${expandable} 项指标`, `${rows.length} read from the saved candidate file · expand a candidate for all ${expandable} metrics`) }}</small>
      </div>
      <div v-if="rows.length" class="candidate-table-actions">
        <button class="text-button" @click="copyOrderList">
          <component :is="copied === 'order' ? Check : Copy" :size="13" />{{ copied === 'order' ? t('已复制', 'Copied') : t('复制订购清单', 'Copy order list') }}
        </button>
        <button class="text-button" @click="copyFasta">
          <component :is="copied === 'fasta' ? Check : Copy" :size="13" />{{ copied === 'fasta' ? t('已复制', 'Copied') : 'FASTA' }}
        </button>
        <button class="text-button" @click="download"><Download :size="13" />{{ t('下载', 'Download') }}</button>
        <button v-if="rows.length > 1" class="text-button" @click="toggleAll">{{ allOpen ? t('全部收起', 'Collapse all') : t('全部展开', 'Expand all') }}</button>
      </div>
    </header>

    <p v-if="busy" class="candidate-table-note" role="status">{{ t('正在校验并读取序列…', 'Verifying and reading sequences…') }}</p>
    <p v-else-if="error" class="candidate-table-warning" role="alert">{{ error }} <button class="text-button" @click="load">{{ t('重试', 'Retry') }}</button></p>

    <template v-else-if="rows.length">
      <p v-if="marginWarning" class="candidate-table-warning" role="status">{{ marginWarning }}</p>
      <ul class="candidate-cards">
        <li v-for="row in rows" :key="row.candidate_id" class="candidate-card" :class="{ open: isOpen(row) }">
          <div class="candidate-card-head">
            <label v-if="selectable" class="candidate-pick" :title="t('选它继续', 'Take this one forward')">
              <input type="checkbox" :checked="isPicked(row.candidate_id)" :aria-label="t('选择 ', 'Select ') + row.candidate_id" @change="pick(row.candidate_id)">
            </label>
            <button class="candidate-summary" :aria-expanded="isOpen(row)" @click="toggle(row)">
            <strong>{{ row.candidate_id }}</strong>
            <small v-if="row.control_status" class="candidate-tag">{{ t('对照', 'control') }}</small>
            <code>{{ row.sequence }}</code>
            <span class="candidate-summary-figures">
              <span>{{ row.length }} aa</span>
              <span>q {{ num(row.net_charge, 1) }}</span>
              <span v-if="aggregation(row)" :class="{ watch: overWatch(row) }"
                :title="t('疏水段聚集倾向的启发式代理值，0–1；≥0.72 在本代码里会触发聚集关注。不是实测聚集结果。',
                          'Heuristic 0–1 proxy for hydrophobic-block aggregation; at or above 0.72 this codebase raises an aggregation watch. Not a measured aggregation result.')">{{ t('聚集', 'agg') }} {{ num(aggregation(row)!.value, 2) }}{{ overWatch(row) ? t(' 关注', ' watch') : '' }}</span>
              <span v-if="metricOf(row, 'amphipathicity', 'gravy_kyte_doolittle')">GRAVY {{ num(metricOf(row, 'amphipathicity', 'gravy_kyte_doolittle')!.value, 2) }}</span>
              <span v-if="metricOf(row, 'amphipathicity', 'hydrophobic_moment_alpha')">μH {{ num(metricOf(row, 'amphipathicity', 'hydrophobic_moment_alpha')!.value, 2) }}</span>
            </span>
            <span class="candidate-summary-more">{{ isOpen(row) ? t('收起', 'Less') : t('展开', 'More') }}</span>
            </button>
            <button class="text-button candidate-copy" :aria-label="t('复制序列 ', 'Copy sequence ') + row.candidate_id" @click="copyRow(row)">
              <component :is="copied === row.candidate_id ? Check : Copy" :size="13" />{{ copied === row.candidate_id ? t('已复制', 'Copied') : t('复制', 'Copy') }}
            </button>
          </div>

          <template v-if="isOpen(row)">

          <!-- The four a designer checks first, grouped the way the question is
               actually asked: one number drives whether it reaches the membrane at
               all, three drive whether it also reaches red cells. Order and choice
               follow the Random Forest study of hemolytic vs non-hemolytic AMPs,
               which puts aggregation propensity first and calls GRAVY the superior
               discriminator. Exact and calculated only; predictions are kept below
               and separately, because a predicted MIC is the weakest statement
               available about a peptide and reads as the strongest beside a count. -->
          <dl class="candidate-facts">
            <div class="facts-group"><span>{{ t('活性侧', 'Reaching the membrane') }}</span></div>
            <div><dt>{{ t('净电荷', 'Net charge') }}</dt><dd class="lead">{{ num(row.net_charge, 2) }}</dd></div>
            <div><dt>{{ t('长度', 'Length') }}</dt><dd>{{ row.length }} aa</dd></div>
            <div class="facts-group"><span>{{ t('选择性侧 · 与溶血相关', 'Selectivity · what tracks hemolysis') }}</span></div>
            <div v-if="aggregation(row)"><dt>{{ t('聚集倾向', 'Aggregation') }}</dt>
              <dd class="lead" :class="{ watch: overWatch(row) }">{{ num(aggregation(row)!.value, 2) }}<template v-if="overWatch(row)"> · {{ t('≥0.72 关注', '≥0.72 watch') }}</template></dd></div>
            <div v-if="metricOf(row, 'amphipathicity', 'gravy_kyte_doolittle')"><dt>GRAVY</dt>
              <dd class="lead">{{ num(metricOf(row, 'amphipathicity', 'gravy_kyte_doolittle')!.value, 2) }}</dd></div>
            <div v-if="metricOf(row, 'amphipathicity', 'hydrophobic_moment_alpha')"><dt>{{ t('α 疏水矩', 'α moment') }}</dt>
              <dd class="lead">{{ num(metricOf(row, 'amphipathicity', 'hydrophobic_moment_alpha')!.value, 2) }}</dd></div>
          </dl>

          <div v-if="neighbourOf(row).length" class="candidate-band measured">
            <span class="candidate-band-label">{{ t('邻近已知肽的实测值', 'Measured on a related peptide') }}</span>
            <span v-for="(entry, index) in neighbourOf(row)" :key="entry.name + index" class="candidate-figure">
              {{ shortName(entry.name) }} <b>{{ show(entry.value) }}</b><i v-if="entry.unit">{{ entry.unit }}</i><i
                v-if="entry.subject" class="subject">· {{ entry.subject }}</i>
            </span>
            <small>{{ t('测的是别的肽，不是这一条。', 'These were measured on a different peptide, not this one.') }}</small>
          </div>

          <div v-if="row.predicted_mic_um != null || row.predicted_hc50_um != null" class="candidate-band predicted">
            <span class="candidate-band-label">{{ t('探索性模型估计', 'Exploratory model estimate') }}</span>
            <span v-if="row.predicted_mic_um != null" class="candidate-figure" :title="t('模型估计，非实测 MIC；查看模型验证与目标范围。', 'Model estimate, not measured MIC; inspect validation and target scope.')">MIC ≈ <b>{{ num(row.predicted_mic_um, 1) }}</b><i>µM</i></span>
            <span v-if="row.predicted_hc50_um != null" class="candidate-figure">HC50 <b>{{ num(row.predicted_hc50_um, 1) }}</b><i>µM</i></span>
            <span v-if="row.selectivity_index != null" class="candidate-figure">HC50/MIC
              <b class="ratio" :class="band(row.selectivity_index)">{{ num(row.selectivity_index, 2) }}</b></span>
          </div>

          <p v-if="(row.liabilities || []).length || metricOf(row, 'novelty', 'nearest_name')" class="candidate-meta">
            <span v-if="(row.liabilities || []).length">{{ t('稳定性隐患：', 'Liabilities: ') }}{{ row.liabilities!.join(' · ') }}</span>
            <span v-if="metricOf(row, 'novelty', 'nearest_name')">{{ t('最近同源：', 'Nearest known: ') }}{{ show(metricOf(row, 'novelty', 'nearest_name')!.value) }}<template
              v-if="metricOf(row, 'novelty', 'nearest_identity')"> · {{ num(metricOf(row, 'novelty', 'nearest_identity')!.value, 0) }}%</template></span>
          </p>

          <div v-if="detailAxes(row).length" class="axis-grid">
            <section v-for="axis in detailAxes(row)" :key="axis.axis">
              <h4>{{ axisTitle(axis) }}</h4>
              <dl>
                <template v-for="(entry, index) in axis.metrics" :key="entry.name + index">
                  <dt :class="{ full: wide(entry) }" :title="entry.note || undefined">{{ shortName(entry.name) }}<i>{{ basisLabel(entry.basis) }}</i></dt>
                  <dd :class="{ full: wide(entry) }">{{ show(entry.value) }}<span v-if="entry.unit"> {{ entry.unit }}</span></dd>
                </template>
              </dl>
            </section>
          </div>
          <p class="axis-footnote">{{ t('从精确计数到模型预测依次排列。预测 MIC 受培养基、接种量、板材和判读规则影响，实验室之间不可直接比较，只能作为其中一个维度。', 'Ordered from exact counts to model predictions. Predicted MIC depends on medium, inoculum, plate material and reading rule and is not comparable between laboratories; treat it as one axis, not the ranking.') }}</p>
          </template>
        </li>
      </ul>
      <div v-if="selectable && picked.length" class="candidate-chosen">
        <span>{{ t(`已选 ${picked.length} 条`, `${picked.length} selected`) }} · {{ picked.join(t('、', ', ')) }}</span>
        <button class="primary small-button" @click="emit('choose', [...picked])">{{ t('就用这几条继续', 'Take these forward') }}</button>
        <button class="text-button" @click="picked = []">{{ t('清空', 'Clear') }}</button>
      </div>
      <!-- Read back against the source (Briefings in Bioinformatics 2025, Random Forest over
           DBAASP) and two thirds of the old line pointed the wrong way. It listed hydrophobic
           moment 1.2 and net charge 3.3 as haemolytic characteristics; in that study
           antimicrobial peptides average the same moment, 1.2, and a HIGHER charge, 4.5. So a
           reader comparing their own high-charge candidate against "3.3" drew a conclusion the
           data does not support. Both groups are given now, so it is visible which features
           separate them and which do not, and the moment carries the caveat that the source
           states no scale -- it only says the value came from DBAASP -- so it is not comparable
           to the μH shown above, which is computed here on Kyte-Doolittle. -->
      <p class="candidate-table-note candidate-reference">{{ t(
        '参照（人群均值，不是门槛）：在一项用随机森林区分溶血肽与抗菌肽的研究里，溶血肽 GRAVY 均值 0.51；α 疏水矩两组都是 1.2，不区分；净电荷溶血肽 3.3、抗菌肽 4.5——抗菌肽反而更高，所以电荷高不等于更溶血。该研究把体外聚集倾向列为最重要的区分变量。另外那篇没有写疏水矩用的是哪个标度（只说来自 DBAASP），所以它和上面显示的 μH（本工具按 Kyte-Doolittle 算）不能直接比。这是该数据集的分布，不是你这批的判定标准。',
        'For reference, as population means and not thresholds: in a Random Forest study separating haemolytic peptides from antimicrobial ones, haemolytic peptides averaged GRAVY 0.51; the hydrophobic moment was 1.2 in both groups, so it does not separate them; and net charge was 3.3 for haemolytic against 4.5 for antimicrobial -- higher charge is not the haemolytic direction. In vitro aggregation propensity was its single most important discriminator. That paper does not state which scale its moment used, only that it came from DBAASP, so it is not directly comparable to the μH above, which is computed here on Kyte-Doolittle. That is the distribution in that dataset, not a bar for this batch.') }}</p>
      <p v-if="modelNote" class="candidate-table-note">{{ modelNote }}</p>
      <p v-if="copied === 'failed'" class="candidate-table-warning" role="alert">{{ t('剪贴板不可用，请手动选中或下载。', 'Clipboard unavailable. Select the text or download instead.') }}</p>
    </template>
    <p v-else class="candidate-table-note">{{ t('这个文件里没有匹配的候选。', 'No matching candidates in this file.') }}</p>
  </section>
</template>

<style scoped>
/* One card per peptide, read top to bottom, instead of a forty-six column table
   that scrolled sideways and put a predicted MIC beside a residue count as if the
   two were the same kind of fact. Order is evidence order: what was counted, then
   what was measured on a neighbour, then what a model guessed. */
/* Collapsed by default: the summary line carries the sequence and the four numbers
   a designer checks, which is the contract -- a summary that does not say enough to
   decide turns the fold into friction. The trigger is labelled, not a bare chevron. */
.candidate-summary{display:flex;align-items:baseline;gap:3px 10px;flex-wrap:wrap;width:100%;
  background:none;border:0;padding:0;text-align:left;cursor:pointer;color:inherit;font:inherit}
.candidate-summary strong{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px}
.candidate-summary>code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;
  letter-spacing:.5px;word-break:break-all;background:var(--sunken);border-radius:7px;padding:5px 8px}
.candidate-summary-figures{order:2;flex-basis:100%;display:flex;flex-wrap:wrap;gap:4px 12px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.candidate-summary-more{order:1;margin-left:auto;font-size:12px;color:var(--accent,var(--accent));white-space:nowrap}
.facts-group{flex-basis:100%;margin-top:2px}
.facts-group span{font-size:12px;color:var(--muted)}
.candidate-facts dd.lead{font-weight:600}
.candidate-reference{font-size:12px;line-height:1.6}
/* Rows, not cards. Each of these sat in its own bordered, rounded, filled box inside the
   table's bordered, rounded, filled box -- two frames around one candidate, and a third and
   fourth inside when a formulation block rendered. A list of like things needs one frame and
   a hairline between the items; the box around each row was saying nothing the row did not.
   The open one is marked with a rule down its left edge, the same mark selection uses
   everywhere else in the interface. */
.candidate-cards{list-style:none;margin:6px 0 0;padding:0;display:grid}
.candidate-card{padding:9px 2px;display:grid;gap:8px}
.candidate-card + .candidate-card{border-top:1px solid var(--line)}
.candidate-card.open{padding:11px 2px 11px 12px;box-shadow:inset 2px 0 0 var(--accent)}
.candidate-card.open .candidate-summary-figures{display:none}
.subject{font-style:normal;color:var(--muted);font-size:12px;margin-left:4px}
.candidate-card-head{gap:10px}
.candidate-summary{flex:1;min-width:0}
.candidate-copy{flex:none}
.candidate-card-head{display:flex;align-items:baseline;gap:8px}
.candidate-card-head strong{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px}
.candidate-facts{display:flex;flex-wrap:wrap;gap:6px 18px;margin:0;font-size:12px}
.candidate-facts>div{display:flex;align-items:baseline;gap:5px}
.candidate-facts dt{color:var(--muted)}
.candidate-facts dd{margin:0;font-variant-numeric:tabular-nums}
.candidate-band{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;font-size:12px;
  border-left:2px solid var(--line);padding:5px 0 5px 9px}
.candidate-band.predicted{border-left-color:var(--warn)}
.candidate-band.measured{border-left-color:var(--ok)}
.candidate-band-label{flex-basis:100%;color:var(--muted);font-size:12px}
.candidate-band small{flex-basis:100%;color:var(--muted);font-size:12px}
.candidate-figure{font-variant-numeric:tabular-nums}
.candidate-figure b{font-weight:600}
.candidate-figure i{font-style:normal;color:var(--muted);margin-left:2px}
.candidate-meta{margin:0;font-size:12px;color:var(--muted);display:flex;flex-wrap:wrap;gap:4px 16px}
/* Two columns of label/value, never three, so a long value cannot ride over the
   next label -- which is what the old expanded row did. */
.candidate-card .axis-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px 22px;margin-top:2px}
.candidate-card .axis-grid h4{margin:0 0 3px;font-size:12px;font-weight:500;color:var(--secondary)}
.candidate-card .axis-grid dl{display:grid;grid-template-columns:1fr auto;gap:2px 12px;margin:0;font-size:12px}
.candidate-card .axis-grid dt{color:var(--muted);min-width:0;overflow-wrap:anywhere}
.candidate-card .axis-grid dt i{font-style:normal;font-size:12px;opacity:.7;margin-left:5px}
.candidate-card .axis-grid dd{margin:0;text-align:right;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.candidate-card .axis-grid dt.full,.candidate-card .axis-grid dd.full{grid-column:1/-1;text-align:left}
.candidate-card .axis-grid dd.full{color:var(--secondary);margin-bottom:4px}
@media (max-width:560px){.candidate-card .axis-grid{grid-template-columns:1fr}}

.candidate-table { border: 1px solid var(--line); border-radius: 14px; padding: 14px 16px; margin: 16px 0; background: var(--paper); min-width: 0; }
header { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: baseline; justify-content: space-between; margin-bottom: 10px; }
header strong { font-size: 13px; display: block; }
header small { color: var(--muted); font-size: 12px; }
.candidate-table-actions { display: flex; flex-wrap: wrap; gap: 4px 12px; }
.candidate-table-actions .text-button, .candidate-card .text-button { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; }
.candidate-tag { display: inline-block; margin-left: 6px; font-weight: 400; color: var(--muted); font-size: 12px; }
.ratio { display: inline-block; padding: 1px 7px; border-radius: 999px; font-variant-numeric: tabular-nums; }
/* Colour repeats what the warning already says in words; it never carries the
   meaning alone, so a colour-blind or monochrome reader loses nothing. */
.ratio.risk { background: color-mix(in srgb, var(--error) 16%, transparent); color: var(--error); }
.ratio.caution { background: color-mix(in srgb, var(--muted) 18%, transparent); color: var(--secondary); }
.ratio.clear { background: var(--accent-soft); color: var(--accent); }
.axis-footnote { color: var(--muted); font-size: 12px; margin: 12px 0 0; }
.candidate-table-note { color: var(--muted); font-size: 12px; margin: 8px 0 0; }
.candidate-table-warning { font-size: 12px; margin: 0 0 10px; padding: 8px 10px; border-left: 3px solid var(--error); background: color-mix(in srgb, var(--error) 8%, transparent); color: var(--ink); border-radius: 0 6px 6px 0; }
/* Over the watch line, stated in words by the title and the row label as well --
   colour never carries it alone. */
.watch{color:var(--error)}
@media (max-width: 620px) {
  .candidate-table { padding: 12px; }
  .candidate-summary > code { font-size: 12px; }
}
</style>
