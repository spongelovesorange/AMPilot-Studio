<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { LoaderCircle, Download, ChevronRight, ArrowLeft } from './icons';
import ResearchValue from './ResearchValue.vue';
import CandidateSequences from './CandidateSequences.vue';
import ResearcherInput from './ResearcherInput.vue';
import AnalysisLibrary from './AnalysisLibrary.vue';
import '../styles/formulation-reading.css';
import '../styles/research-feedback.css';
const props = defineProps<{ threadId: string; itemId: string; items: Record<string, any>[]; notes: Record<string, any>[]; decisions: Record<string, any>[]; busy: boolean; noteSeed?: Record<string, any> | null; noteTarget?: { id: string; token: number } | null; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const kindLabels: Record<string, [string, string]> = { generation: ['生成', 'Generation'], evaluation: ['评估', 'Evaluation'], construct: ['构建', 'Construct'], figure: ['图示', 'Figure'], formulation: ['制剂', 'Formulation'], reference: ['参比肽', 'Reference peptide'] };
const kindLabel = (kind: string) => t(...(kindLabels[kind] || [label(kind), label(kind)]));
const tabLabels: Record<string, [string, string]> = { properties: ['属性', 'Properties'], models: ['模型', 'Models'], database: ['数据库', 'Database'], risks: ['风险', 'Risks'] };
const tabLabel = (key: string) => t(...(tabLabels[key] || [label(key), label(key)]));
const emit = defineEmits<{ open: [id: string]; discuss: [text: string]; explore: [id: string]; updated: []; undo: [id: string]; decision: [decision?: Record<string, any>]; source: [id: string]; evidence: [id: string]; input: []; seeded: []; located: [] }>();
const panelRoot = ref<HTMLElement>();
let indexPosition = 0, indexTrigger: HTMLElement | null = null, focusAfterLoad = !!props.itemId;
watch(() => props.itemId, async (id, previous) => {
  focusAfterLoad = !!id;
  if (!previous && id) { indexPosition = panelRoot.value?.scrollTop || 0; const trigger = document.activeElement as HTMLElement; indexTrigger = panelRoot.value?.contains(trigger) ? trigger : null; }
  await nextTick();
  if (!panelRoot.value || !panelRoot.value.getClientRects().length) return;
  panelRoot.value.scrollTop = id ? 0 : indexPosition;
  if (!id && indexTrigger?.isConnected) indexTrigger.focus({ preventScroll: true });
});
const data = ref<Record<string, any> | null>(null), error = ref(''), candidateId = ref(''), tab = ref('properties');
const slowLoad = ref(false);
const selectedMeta = computed(() => props.items.find(item => item.id === props.itemId));
let serial = 0, controller: AbortController | undefined;
let loadTimer: ReturnType<typeof setTimeout> | undefined, slowTimer: ReturnType<typeof setTimeout> | undefined;
async function loadAnalysis() {
  controller?.abort(); clearTimeout(loadTimer); clearTimeout(slowTimer);
  const focusWanted = focusAfterLoad, trigger = document.activeElement; focusAfterLoad = false;
  const request = ++serial; data.value = null; error.value = ''; candidateId.value = '';
  slowLoad.value = false;
  if (!props.itemId) return;
  const current = new AbortController(); controller = current;
  let timedOut = false;
  slowTimer = setTimeout(() => { if (request === serial) slowLoad.value = true; }, 6000);
  loadTimer = setTimeout(() => { timedOut = true; current.abort(); }, 20000);
  try {
    const response = await fetch(`/api/studio/threads/${props.threadId}/research/${props.itemId}`, { signal: current.signal });
    if (!response.ok) throw new Error('Could not open this analysis. Please try again.');
    const result = await response.json();
    if (request === serial) {
      data.value = result; await nextTick();
      if (focusWanted && panelRoot.value?.getClientRects().length && (document.activeElement === document.body || document.activeElement === trigger)) panelRoot.value.querySelector<HTMLElement>('.research-heading h2')?.focus({ preventScroll: true });
    }
  }
  catch (e: any) { if (request === serial && (!current.signal.aborted || timedOut)) error.value = timedOut ? t('打开这项分析耗时过长。已保存的结果仍然可用，可以重新尝试打开。', 'Opening this analysis took too long. The saved results are still available; try opening them again.') : e.message; }
  finally { if (request === serial) { clearTimeout(loadTimer); clearTimeout(slowTimer); } }
}
watch([() => props.threadId, () => props.itemId, () => selectedMeta.value?.version], loadAnalysis, { immediate: true });
onBeforeUnmount(() => { ++serial; controller?.abort(); clearTimeout(loadTimer); clearTimeout(slowTimer); });
const candidate = computed(() => data.value?.payload?.candidates?.find((c: any) => c.candidate_id === candidateId.value));
const candidateConstructs = computed(() => props.items.filter(i => i.kind === 'construct' && i.candidate_ids?.includes(candidateId.value)).sort((a, b) => b.updated.localeCompare(a.updated)));
// A candidate that satisfies the direction asked for but sits under the literature's
// conventional floor for it. Reported, never used to reject: the researcher decides.
function marginalCheck(row: any) { return (row.constraint_checks || []).find((c: any) => c.status === 'marginal'); }
function neighborCount(id: string) { return data.value?.payload?.candidates?.find((c: any) => c.candidate_id === id)?.neighbors?.length ?? 0; }
const candidateSummary = computed(() => data.value?.payload?.summary?.find((c: any) => c.candidate_id === candidateId.value));
const dossier = computed(() => candidate.value?.dossier?.candidate_dossier);
const sections = computed(() => dossier.value?.metric_sections || {});
const formulationGroups = computed(() => {
  const payload = data.value?.payload || {};
  const linked = new Set(payload.linked_source_ids || []);
  const studies = payload.study_comparison || (payload.sources || []).map((source: any) => ({
    ...source, source_id: source.id,
    passages: source.excerpt ? [{ section: source.coverage === 'abstract' ? t('摘要', 'Abstract') : t('原文节选', 'Source excerpt'), text: source.excerpt }] : [],
    reading_gaps: [],
  }));
  return [
    { key: 'selected', title: t('已选论文', 'Selected papers'), description: t('已引入本次研究讨论的研究。', 'Studies brought into this research discussion.'), studies: studies.filter((study: any) => linked.has(study.source_id)) },
    { key: 'library', title: t('文献库来源', 'Library sources'), description: t('来自制剂证据库的背景证据。', 'Background evidence from the formulation library.'), studies: studies.filter((study: any) => !linked.has(study.source_id)) },
  ];
});
const formulationContext = computed(() => Object.fromEntries(Object.entries(data.value?.payload?.context || {}).filter(([key]) => key !== 'context_id')));
const studyCoverage = (coverage: string) => ((props.zh ? { full_text_excerpts: '全文节选', abstract: '有摘要', excerpt: '原文节选', metadata: '仅有元数据' } : { full_text_excerpts: 'Full-text excerpts', abstract: 'Abstract available', excerpt: 'Source excerpt', metadata: 'Metadata only' }) as Record<string, string>)[coverage] || t('仅有元数据', 'Metadata only');
const label = (key: string) => key.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const formatted = (value: any) => value == null ? '—' : typeof value === 'number' ? Number(value.toFixed(2)) : String(value);
const decisionReview = computed(() => selectedMeta.value?.decision_review || data.value?.decision_review);
const expressionOrder = computed(() => {
  const concept = data.value?.payload?.expression_concept;
  if (!concept) return '';
  return t('建议的蛋白顺序（N → C）：', 'Proposed protein order (N → C): ') + concept.proposed_role_order.map((role: string) => role === 'mature_peptide' ? t('成熟AMP候选', 'Mature AMP candidate') : concept[role]).join(' → ');
});
const figureUrl = (id: string) => `/api/studio/threads/${props.threadId}/research/${id}/figure`;
function download() { if (!data.value) return; const url = URL.createObjectURL(new Blob([JSON.stringify(data.value, null, 2)], { type: 'application/json' })); const anchor = document.createElement('a'); anchor.href = url; anchor.download = data.value.title + '.json'; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
</script>
<template>
  <div ref="panelRoot" class="inspector-scroll research-panel">
    <div v-show="!itemId" class="research-index">
      <AnalysisLibrary :items="items" :zh="zh" @open="emit('open', $event)" @input="emit('input')" />
      <ResearcherInput v-if="threadId" :key="threadId" :thread-id="threadId" :seed="noteSeed" :focus-request="noteTarget" @located="emit('located')" @seeded="emit('seeded')" :notes="notes" :decisions="decisions" :items="items" :busy="busy" :zh="zh" @updated="emit('updated')" @discuss="emit('discuss', $event)" @open="emit('open', $event)" @undo="emit('undo', $event)" @decision="emit('decision', $event)" @source="emit('source', $event)" />
    </div>
    <template v-if="itemId"><button class="text-button back" @click="emit('open', '')"><ArrowLeft :size="14" />{{ t('返回已保存的分析', 'Back to saved analyses') }}</button>
      <div v-if="!data" class="analysis-loading">
        <h2 v-if="selectedMeta">{{ selectedMeta.title }}</h2>
        <template v-if="error"><p role="alert">{{ error }}</p><button class="quiet" @click="loadAnalysis">{{ t('重新尝试打开', 'Try opening again') }}</button></template>
        <div v-else role="status"><LoaderCircle :size="18" class="spin" /><span>{{ slowLoad ? t('仍在打开已保存的详情…', 'Still opening the saved details…') : t('正在打开已保存的分析…', 'Opening saved analysis…') }}</span></div>
        <p v-if="!error" class="subtle">{{ slowLoad ? t('打开的同时你仍可以继续讨论你的研究。', 'You can keep discussing your research while this opens.') : selectedMeta?.summary }}</p>
      </div>
      <template v-if="data"><div class="research-heading"><span class="eyebrow">{{ kindLabel(data.kind) }} · {{ t('版本', 'Version') }} {{ data.version }}</span><h2 tabindex="-1">{{ data.title }}</h2><p>{{ data.summary }}</p><button class="text-button" @click="download"><Download :size="14" />{{ t('下载完整分析', 'Download full analysis') }}</button></div>
        <CandidateSequences v-if="['generation', 'evaluation'].includes(data.kind) && data.payload.attachment_id" :thread-id="threadId" :attachment-id="data.payload.attachment_id" :candidate-id="candidateId" :zh="zh" />
        <template v-if="data.kind === 'generation'">
          <p class="analysis-note">{{ t(`本地训练模型 TC-SRF · 实际输出 ${data.payload.returned_count} / 请求 ${data.payload.requested_count} 条。候选仍需实验验证。`, `Local trained model TC-SRF · Returned ${data.payload.returned_count} / requested ${data.payload.requested_count}. Candidates still need experimental validation.`) }}</p>
          <dl class="research-core"><dt>{{ t('批次', 'Batch') }}</dt><dd>{{ data.payload.batch_id }}</dd><dt>{{ t('生成耗时', 'Generation time') }}</dt><dd>{{ data.payload.generation_seconds ?? '—' }} s</dd><dt>{{ t('内部小批次', 'Internal chunk') }}</dt><dd>{{ data.payload.internal_chunk_limit ?? '—' }}</dd><dt>{{ t('长度抽样', 'Length sampling') }}</dt><dd>{{ t('原始经验分布；本模型上限 48。长度范围是输出筛选条件。', "Raw empirical distribution; this model's cap is 48. Length range is an output filter.") }}</dd></dl>
          <a v-if="data.payload.attachment_id" class="text-button" :href="`/api/studio/threads/${threadId}/files/${data.payload.attachment_id}/download`" download>{{ t('下载原始候选CSV', 'Download original candidate CSV') }}</a>
          <details class="analysis-detail" open><summary>{{ t('模型与统计文件来源', 'Model & statistics provenance') }}</summary><ResearchValue :value="data.payload.model_provenance" :zh="zh" /><ResearchValue :value="data.payload.generator_run?.length_sampling" :zh="zh" /></details>
          <details class="analysis-detail"><summary>{{ t('需求与实际条件', 'Requested vs. applied conditions') }}</summary><ResearchValue :value="data.payload.condition" :zh="zh" /><ResearchValue :value="data.payload.applied_defaults" :zh="zh" /></details>
          <details class="analysis-detail"><summary>{{ t('每批种子与筛选记录', 'Per-batch seeds & filtering log') }} · {{ data.payload.attempts?.length || 0 }}</summary><ResearchValue :value="data.payload.attempts" :zh="zh" /></details>
        </template>
        <template v-else-if="data.kind === 'evaluation'">
          <p class="analysis-note">{{ t('计算得到的属性性质用于辅助比较。活性、安全性与制剂表现均尚未经过验证。', 'Computed properties support comparison. Activity, safety and formulation performance remain unvalidated.') }}</p>
          <div v-if="!candidate" class="table-scroll"><table class="candidate-comparison"><thead><tr><th>{{ t('候选', 'Candidate') }}</th><th>{{ t('实测', 'Measured') }}<small>{{ t('你的湿实验数据', 'Your wetlab data') }}</small></th><th>{{ t('长度', 'Length') }}</th><th>{{ t('电荷', 'Charge') }}</th><th>GRAVY<small>{{ t('疏水性', 'Hydrophobicity') }}</small></th><th>μH<small>{{ t('Eisenberg 疏水矩', 'Eisenberg moment') }}</small></th><th>HC50 (μM)<small>{{ t('探索性预测', 'Exploratory prediction') }}</small></th><th>{{ t('AMP 概率', 'AMP probability') }}<small>{{ t('已发表模型', 'published model') }}</small></th><th>{{ t('革兰氏阴性活性', 'Gram(−) activity') }}</th><th>{{ t('哺乳细胞毒性', 'Mammalian cytotoxicity') }}<small>{{ t('本地 IC50 模型，留出 R² −0.14', 'local IC50 model, held-out R² −0.14') }}</small></th><th>{{ t('已保存邻居', 'Saved neighbors') }}</th><th>{{ t('审查', 'Review') }}</th></tr></thead><tbody><tr v-for="row in data.payload.summary" :key="row.candidate_id"><td><button class="text-button" @click="candidateId = row.candidate_id">{{ row.candidate_id }}</button></td><td class="measured-cell"><span v-if="row.measured?.length" v-for="m in row.measured" :key="m.endpoint" class="measured-badge" :class="{ 'measured-badge-discrepant': (m.fold_difference_from_prediction ?? m.fold_difference_is_at_least ?? 0) >= 2 }" :title="`${m.endpoint} ${m.qualifier}${m.value} ${m.unit} · ${m.condition}` + (m.predicted_value != null ? t(` · 预测值 ${m.predicted_value} ${m.predicted_unit || ''}`, ` · predicted ${m.predicted_value} ${m.predicted_unit || ''}`) : '') + (m.prediction_not_comparable ? ' · ' + m.prediction_not_comparable : '') + (m.conversion_caveat ? ' · ' + m.conversion_caveat : '')">{{ m.endpoint }} {{ m.qualifier === '=' ? '' : m.qualifier }}{{ m.value }} {{ m.unit }}<template v-if="m.value_um != null && m.converted_from">· {{ m.value_um }} µM</template><template v-if="m.fold_difference_from_prediction">· {{ m.fold_difference_from_prediction }}{{ t('× 相对预测值', '× vs prediction') }}</template><template v-else-if="m.fold_difference_is_at_least">· {{ t('至少 ', 'at least ') }}{{ m.fold_difference_is_at_least }}{{ t('× 相对预测值（下界）', '× vs prediction (a floor)') }}</template><template v-else-if="m.prediction_not_comparable">· {{ t('与预测单位不同，未换算', 'different unit from the prediction; not converted') }}</template></span><span v-else class="subtle">—</span></td><td>{{ row.length }}</td><td>{{ formatted(row.charge) }}<small>pH {{ row.charge_ph }}</small></td><td>{{ formatted(row.gravy) }}</td><td>{{ formatted(row.hydrophobic_moment_alpha_proxy) }}<small>{{ t('α 角 100°，非已解析结构', 'at the 100° helical angle, not a solved structure') }}</small></td><td>{{ formatted(row.predicted_hc50_um) }}<small v-if="row.predicted_hc50_model">{{ row.predicted_hc50_model }} · {{ t('非安全性排名', 'Not a safety ranking') }}</small></td><td>{{ formatted(row.review_signals?.amp_probability_label?.display_value) }}<small v-if="row.review_signals?.amp_probability_label?.model_name">{{ row.review_signals.amp_probability_label.model_name }}<template v-if="row.review_signals.amp_probability_label.published_method"> · {{ t('已发表', 'published') }}</template></small></td><td>{{ row.review_signals?.gram_negative_activity?.label ?? '—' }}</td><td>{{ row.review_signals?.general_toxicity_review?.label ?? '—' }}</td><td>{{ neighborCount(row.candidate_id) }}<small>{{ t('不代表实测等效性', 'No measured equivalence implied') }}</small></td><td><span v-if="row.constraint_checks?.some((c: any) => c.status === 'mismatch')">{{ t('约束不匹配', 'Constraint mismatch') }}</span><span v-else-if="marginalCheck(row)" class="constraint-marginal" :title="marginalCheck(row).note">{{ t('勉强达标', 'Marginal') }}<small>{{ marginalCheck(row).constraint }}</small></span><span v-else>{{ t('尚未验证', 'Unvalidated') }}</span></td></tr></tbody></table><p class="subtle table-caption">{{ t("更多属性（溶解性、聚集倾向、可制造性、序列复杂度、模型一致性）在每个候选各自的页面中 — 点击上方候选查看。", "More properties (solubility, aggregation, manufacturability, sequence complexity, model agreement) are on each candidate's own page — open a candidate above.") }}</p></div>
          <template v-if="candidate"><button class="text-button back" @click="candidateId = ''"><ArrowLeft :size="14" />{{ t('比较候选', 'Compare candidates') }}</button><h3>{{ candidateId }}</h3><dl class="research-core"><dt>{{ t('长度', 'Length') }}</dt><dd>{{ candidateSummary.length }} {{ t('个残基', 'residues') }}</dd><dt>{{ t('估算电荷', 'Estimated charge') }}</dt><dd>{{ formatted(candidateSummary.charge) }} {{ t('于', 'at') }} pH {{ candidateSummary.charge_ph }}</dd><dt>{{ t('平均质量', 'Average mass') }}</dt><dd>{{ formatted(candidateSummary.average_mass_da ?? candidateSummary.mass_da) }} Da</dd><template v-if="candidateSummary.monoisotopic_mass_da != null"><dt>{{ t('单同位素质量', 'Monoisotopic mass') }}</dt><dd>{{ formatted(candidateSummary.monoisotopic_mass_da) }} Da</dd></template><dt>{{ t('估算等电点 pI', 'Estimated pI') }}</dt><dd>{{ candidateSummary.charge_method ? formatted(candidateSummary.pi) : t('需要整肽计算', 'Whole-peptide calculation needed') }}</dd></dl><p class="subtle">{{ candidateSummary.chemistry_assumption || t('此前仅按侧链计算的电荷摘要；需按整肽化学重新计算。', 'Earlier side-chain-only charge summary; recalculate for whole-peptide chemistry.') }}</p><p v-if="candidateSummary.mass_method" class="subtle">{{ candidateSummary.mass_method }}</p><div class="analysis-tabs" role="tablist" :aria-label="t('候选详情', 'Candidate details')"><button v-for="key in ['properties', 'models', 'database', 'risks']" :key="key" role="tab" :aria-selected="tab === key" :class="{ active: tab === key }" @click="tab = key">{{ tabLabel(key) }}</button></div>
            <div v-if="tab === 'properties'" class="metric-sections"><details v-for="key in ['calculated_exact', 'calculated_method_dependent', 'chemistry_dependent']" :key="key"><summary>{{ label(key) }}<small>{{ Object.keys(sections[key] || {}).length }} {{ t('项属性', 'properties') }}</small></summary><div v-for="(metric, name) in sections[key]" :key="name" class="metric-row"><strong>{{ label(String(name)) }}</strong><ResearchValue :value="metric.value ?? metric.status" :zh="zh" /><details class="metric-method"><summary>{{ t('方法与局限', 'Method & limits') }}</summary><ResearchValue :value="Object.fromEntries(Object.entries(metric).filter(([key]) => key !== 'value'))" :zh="zh" /></details></div></details></div>
            <div v-if="tab === 'models'"><p class="analysis-note">{{ t('本地训练模型的预测结果为探索性质。解读数值前请先查看其验证局限。', 'Local trained predictions are exploratory. See validation limits before interpreting numerical outputs.') }}</p><details v-for="model in candidate.predictions" :key="model.model_name" class="analysis-detail"><summary>{{ model.model_name }}</summary><ResearchValue :value="model" :zh="zh" /></details><p v-if="!candidate.predictions.length">{{ t('没有可用的训练模型输出。', 'No trained model output was available.') }}</p><details class="analysis-detail"><summary>{{ t('验证情况与被排除的替代指标', 'Validation and excluded proxies') }}</summary><ResearchValue :value="data.payload.model_readiness" :zh="zh" /><ResearchValue :value="candidate.excluded_proxy_endpoints" :zh="zh" /></details></div>
            <div v-if="tab === 'database'"><p class="analysis-note">{{ t('本地AMP数据库中的相似性不代表活性等效，也不代表全球范围内的新颖性。', 'Similarity within the local AMP database does not establish equivalent activity or worldwide novelty.') }}</p><details v-for="(neighbor, i) in candidate.neighbors" :key="i" class="analysis-detail"><summary>{{ neighbor.name || neighbor.internal_id }} · {{ formatted(neighbor.identity_percent) }}% {{ t('同一性', 'identity') }}</summary><ResearchValue :value="neighbor" :zh="zh" /></details><p v-if="!candidate.neighbors.length">{{ t('在此搜索阈值下没有返回邻居。', 'No neighbors returned at this search threshold.') }}</p></div>
            <div v-if="tab === 'risks'"><ResearchValue :value="{ warnings: dossier.critical_warnings, evidence_gaps: dossier.wetlab_evidence_gaps, heuristic_signals: sections.heuristic_risk_signals }" :zh="zh" /></div>
            <button class="quiet full-width" @click="emit('discuss', t(`在评估 ${data.id} 中审查候选 ${candidateId}。比较各端点的实际数值、单位、验证局限以及现有的邻居测量结果。量化其被纳入或推迟的原因以及扭转判断所需的条件；区分探索性假设与已验证的排除结论。请包含相关的实验对照，并区分未经验证的scrambled对照与已知的无活性参照。不要再生成更多候选。`, `Review candidate ${candidateId} in evaluation ${data.id}. Compare actual endpoint values, units, validation limits and available neighbor measurements. Quantify the reason for inclusion or deferral and what would reverse it; distinguish exploratory hypotheses from validated exclusions. Include relevant assay controls and distinguish an unvalidated scrambled control from a known inactive reference. Do not generate more candidates.`))">{{ t('讨论这个候选', 'Discuss this candidate') }}</button>
            <section class="candidate-construct-actions"><h4>{{ t('构建体与质粒', 'Construct & plasmid') }}</h4><p class="subtle">{{ t("讨论如何利用你实验室的条件获得这条肽。序列图需要实际的构建体DNA。", "Discuss how to obtain this peptide using your lab's capabilities. A sequence map needs the actual construct DNA.") }}</p>
              <button v-for="construct in candidateConstructs.slice(0, 1)" :key="construct.id" class="quiet full-width" @click="emit('explore', construct.id)"><span>{{ construct.has_sequence ? (construct.sequence_role === 'backbone_reference' ? t('查看关联的参考DNA', 'View linked reference DNA') : t('查看可交互质粒图', 'View interactive plasmid')) : t('打开构建体工作区', 'Open construct workspace') }}<small>{{ construct.decision_review?.status === 'needs_review' ? t('研究者选择已变更 · 需要复核', 'Researcher choice changed · Review needed') : t('最近保存的审查 · ', 'Latest saved review · ') + (construct.has_sequence ? t('已提供DNA记录', 'Supplied DNA record') : t('表达构想', 'Expression concept')) }}</small></span><ChevronRight :size="15" /></button>
              <details v-if="candidateConstructs.length > 1" class="analysis-detail"><summary>{{ t('更早的构建体审查', 'Earlier construct reviews') }} · {{ candidateConstructs.length - 1 }}</summary><button v-for="construct in candidateConstructs.slice(1)" :key="construct.id" class="text-button" @click="emit('explore', construct.id)">{{ new Date(construct.updated).toLocaleString(zh ? 'zh-CN' : 'en-US') }} · {{ construct.has_sequence ? t('已提供DNA', 'Supplied DNA') : t('表达构想', 'Expression concept') }}</button></details>
              <button class="primary full-width" @click="emit('discuss', t(`让我们一起为 ${candidateId} 开发构建体，基于它已保存的评估（${data.id}）、我实验室的条件以及我们已记录的选择。请说明生产方案的选项以及构建其自身可交互质粒图所缺少的信息。帮我决定下一个有意义的选择；保留现有的AMP候选。请先给出一个简明的比较。`, `Let's develop the construct for ${candidateId}, using its saved evaluation (${data.id}), my lab context and our recorded choices. Explain the production options and missing information for its own interactive plasmid map. Help me decide the next meaningful choice; keep the existing AMP candidates. Start with a concise comparison.`))">{{ candidateConstructs.length ? t('一起完善这个构建体', 'Refine this construct together') : t('一起设计一个构建体', 'Design a construct together') }}</button>
            </section>
          </template>
          <details v-if="!candidate" class="analysis-detail"><summary>{{ t('评估覆盖范围与剩余空白', 'Evaluation coverage & remaining gaps') }}</summary><ResearchValue :value="{ ampselect: data.payload.ampselect.status, pipeline_limitation: data.payload.ampselect.error, gaps: data.payload.evidence_gaps, failures: data.payload.failures }" :zh="zh" /></details>
        </template>
        <template v-else-if="data.kind === 'construct'">
          <button class="primary full-width" @click="emit('explore', data.id)">{{ data.payload.sequence_record ? t('打开序列图', 'Open sequence map') : t('打开构建体概念图', 'Open construct concept') }}</button>
          <section v-if="decisionReview?.status === 'needs_review'" class="construct-choice-review" :aria-label="t('构建体决策需要复核', 'Construct decision needs review')"><strong>{{ t('研究者选择已变更', 'Researcher choice changed') }}</strong><p>{{ decisionReview.message }}</p><button class="text-button" @click="emit('discuss', t(`根据我当前的决策审查已保存的构建体 ${data.id}。其表达方式选择 ${decisionReview.decision_id} 已被修改或撤销。请说明其影响，以及哪些概念图或序列检查需要更新。请保留历史审查记录，不要臆造DNA。`, `Review saved construct ${data.id} against my current decisions. Its expression choice ${decisionReview.decision_id} was revised or withdrawn. Explain the impact and which concept or sequence checks need updating. Keep the historical review intact and do not invent DNA.`))">{{ t('一起重新审视这个构建体', 'Revisit this construct together') }}</button></section>
          <p v-if="!data.payload.sequence_record" class="analysis-note">{{ t('基于序列的质粒图需要实际的GenBank文件。打开交互式工作区加载它，或者查看一个明确标注的公开参考示例。', 'A sequence-based plasmid map needs the actual GenBank file. Open the interactive workspace to load it or explore a clearly labelled public reference example.') }}</p>
          <h3 v-if="data.payload.expression_concept">{{ t('表达与多肽回收', 'Expression and peptide recovery') }}</h3>
          <template v-if="data.payload.figure_id">
            <a :href="figureUrl(data.payload.figure_id)" target="_blank" rel="noopener noreferrer" :aria-label="t('以完整尺寸打开构建体图', 'Open construct figure at full size')"><img :src="figureUrl(data.payload.figure_id)" class="research-figure" :alt="data.payload.sequence_record ? t('来自所提供GenBank序列的标注图谱', 'Annotated map from the supplied GenBank sequence') : t('候选关联的表达结构；DNA排布尚未确定', 'Candidate-linked expression architecture; DNA layout not yet determined')"></a>
            <div class="figure-actions"><a class="text-button" :href="figureUrl(data.payload.figure_id)" target="_blank" rel="noopener noreferrer">{{ t('打开完整尺寸图 ↗', 'Open full-size figure ↗') }}</a><a class="text-button" :href="figureUrl(data.payload.figure_id)" download="ampilot-construct.svg"><Download :size="14" />{{ t('下载SVG', 'Download SVG') }}</a></div>
          </template>
          <p class="analysis-note">{{ data.payload.sequence_record ? t('特征位置遵循所提供的DNA记录。翻译匹配并不代表组装正确性、表达情况或成熟肽的实际回收。', 'Feature positions follow the supplied DNA record. Translation matches do not establish assembly correctness, expression or recovery of the mature peptide.') : t('候选关联的结构图。请提供实际的构建体GenBank文件以审查DNA坐标与编码肽匹配。', 'Candidate-linked architecture. Supply the actual construct GenBank file to review DNA coordinates and encoded peptide matches.') }}</p>
          <template v-if="data.payload.expression_concept">
            <h3>{{ decisionReview?.status === 'needs_review' ? t('更早的表达构想', 'Earlier expression concept') : t('已选定的表达构想', 'Chosen expression concept') }}</h3>
            <p>{{ expressionOrder }}</p>
            <p>{{ data.payload.expression_concept.release_strategy }}</p>
            <p v-if="data.payload.expression_concept.product_goal" class="subtle">{{ data.payload.expression_concept.product_goal }}</p>
            <template v-if="data.payload.expression_concept_figure_id && data.payload.expression_concept_figure_id !== data.payload.figure_id">
              <a :href="figureUrl(data.payload.expression_concept_figure_id)" target="_blank" rel="noopener noreferrer" :aria-label="t('以完整尺寸打开表达构想', 'Open expression concept at full size')"><img :src="figureUrl(data.payload.expression_concept_figure_id)" class="research-figure" :alt="t('建议的表达与成熟肽回收方案，与所提供的DNA图谱分开', 'Proposed expression and mature peptide recovery, separate from the supplied DNA map')"></a>
              <a class="text-button" :href="figureUrl(data.payload.expression_concept_figure_id)" target="_blank" rel="noopener noreferrer">{{ t('打开完整尺寸构想 ↗', 'Open full-size concept ↗') }}</a>
            </template>
            <details class="analysis-detail"><summary>{{ t('这张图背后的研究者选择', 'Researcher choice behind this figure') }}</summary><p>{{ data.payload.expression_concept.decision_quote }}</p><p class="subtle">{{ data.payload.expression_concept.validation_status }}</p></details>
          </template>
          <p v-if="data.payload.sequence_link" class="analysis-note"><strong>{{ data.payload.sequence_link.role === 'backbone_reference' ? t('骨架 / 参考DNA', 'Backbone / reference DNA') : data.payload.sequence_link.role === 'unlinked' ? t('序列关联已移除', 'Sequence link removed') : t('待审查的候选构建体', 'Candidate construct for review') }} · v{{ data.version }}</strong><br>{{ data.payload.sequence_link.review?.scope }}<span v-if="data.payload.sequence_link.note"><br>{{ t('研究者备注：', 'Researcher context: ') }}{{ data.payload.sequence_link.note }}</span></p>
          <dl v-if="data.payload.sequence_record" class="research-core"><dt>{{ t('DNA记录', 'DNA record') }}</dt><dd>{{ data.payload.sequence_record.record_id }}</dd><dt>{{ t('长度', 'Length') }}</dt><dd>{{ data.payload.sequence_record.length_bp }} bp</dd><dt>{{ t('拓扑结构', 'Topology') }}</dt><dd>{{ data.payload.sequence_record.topology }}</dd><dt>{{ t('原始文件', 'Original file') }}</dt><dd>{{ data.payload.sequence_record.filename }}</dd></dl>
          <details v-if="data.payload.sequence_record" class="analysis-detail"><summary>{{ t('编码的候选匹配', 'Encoded candidate matches') }}</summary><ResearchValue :value="data.payload.sequence_record.candidate_associations" :zh="zh" /></details>
          <details v-for="key in ['route', 'candidate_identities', 'backbone', 'parts', 'structural_validation', 'decision_status']" :key="key" class="analysis-detail"><summary>{{ label(key) }}</summary><ResearchValue :value="data.payload[key]" :zh="zh" /></details>
        </template>
        <template v-else-if="data.kind === 'figure'"><img :src="figureUrl(data.id)" class="research-figure" :alt="data.payload.alt"></template>
        <template v-else-if="data.kind === 'formulation'">
          <p class="formulation-intro">{{ t('查看相关研究的发现，然后讨论哪些思路可能适合你的项目。', 'Explore what related studies found, then discuss which ideas could fit your project.') }}</p>
          <details class="analysis-detail"><summary>{{ t('研究背景', 'Research context') }}</summary><ResearchValue :value="formulationContext" :zh="zh" /></details>
          <details v-for="group in formulationGroups" :key="data.id + group.key" class="formulation-study-group" :open="group.key === 'selected' && group.studies.length > 0">
            <summary>{{ group.title }} <span class="count">{{ group.studies.length }}</span></summary>
            <p class="formulation-group-description">{{ group.description }}</p>
            <p v-if="!group.studies.length" class="subtle">{{ t(`本次审查中没有保存${group.title}。`, `No ${group.title.toLowerCase()} saved in this review.`) }}</p>
            <details v-for="study in group.studies" :key="study.source_id" class="analysis-detail formulation-study">
              <summary><span>{{ study.title }}<small>{{ study.year || t('年份未知', 'Year unavailable') }} · {{ studyCoverage(study.coverage) }}<template v-if="study.publication_type"> · {{ Array.isArray(study.publication_type) ? study.publication_type.join(', ') : study.publication_type }}</template></small></span></summary>
              <div v-for="(passage, index) in study.passages || []" :key="index" class="formulation-passage"><h4>{{ passage.section || t('原文节选', 'Source excerpt') }}</h4><p>{{ passage.text }}</p><small v-if="passage.truncated">{{ t('节选已缩短，打开原文查看完整上下文。', 'Excerpt shortened. Open the paper for the surrounding context.') }}</small></div>
              <p v-if="!study.passages?.length" class="subtle">{{ t('此来源目前还没有保存摘要或正文节选。', 'No abstract or article passage is saved for this source yet.') }}</p>
              <div v-if="study.reading_gaps?.length || study.limitation" class="formulation-reading-gaps"><h4>{{ t('仍需核实的内容', 'What still needs checking') }}</h4><ul v-if="study.reading_gaps?.length"><li v-for="gap in study.reading_gaps" :key="gap">{{ gap }}</li></ul><p v-if="study.limitation">{{ study.limitation }}</p></div>
              <div class="formulation-study-actions"><button v-if="study.source_id" class="text-button" @click="emit('evidence', study.source_id)">{{ t('打开已保存证据', 'Open saved evidence') }}</button><a v-if="study.url" :href="study.url" target="_blank" rel="noopener noreferrer" class="text-button">{{ t('打开原文 ↗', 'Open original paper ↗') }}</a><button class="text-button" @click="emit('discuss', t(`为我们的制剂问题「${data.payload.context?.route_or_use_context || data.title}」审查 ${study.title}（${study.source_id}）。请说明其有价值的发现、我们可以借鉴的思路、与我们项目的重要差异，以及会改变这项建议的证据。请使用已保存的节选，如有需要可进一步阅读原文。`, `Review ${study.title} (${study.source_id}) for our formulation question: ${data.payload.context?.route_or_use_context || data.title}. Explain its useful findings, what we could borrow as an idea, the important differences from our project, and what evidence would change the recommendation. Use the saved passages and read more of the paper if needed.`))">{{ t('讨论这项研究', 'Discuss this study') }}</button></div>
            </details>
          </details>
          <details v-if="data.payload.assessments?.length" class="analysis-detail formulation-compatibility"><summary>{{ t('候选兼容性', 'Candidate compatibility') }} <span class="count">{{ data.payload.assessments.length }}</span></summary><p class="subtle">{{ t('基于候选属性与文献库证据的探索性检查。', 'Exploratory checks based on candidate properties and library evidence.') }}</p><details v-for="assessment in data.payload.assessments" :key="assessment.candidate_id" class="analysis-detail"><summary>{{ assessment.candidate_id }}</summary><ResearchValue :value="assessment" :zh="zh" /></details></details>
          <details v-if="data.payload.required_comparisons?.length" class="analysis-detail"><summary>{{ t('值得讨论的有用比较', 'Useful comparisons to discuss') }}</summary><ResearchValue :value="data.payload.required_comparisons" :zh="zh" /></details>
          <button class="quiet full-width formulation-discuss" @click="emit('discuss', t(`请基于制剂综述 ${data.id} 为我们的研究提出几个制剂思路。比较最相关的已选论文，说明有价值的相似点与差异，并对思路排序并给出理由。请把已发表的发现与建议区分开，并指出最有可能改变这项建议的新证据。`, `Use formulation review ${data.id} to suggest a few formulation ideas for our research. Compare the most relevant selected papers, explain useful similarities and differences, and rank ideas with reasons. Separate published findings from proposals and identify the new evidence most likely to change the recommendation.`))">{{ t('讨论制剂思路', 'Discuss formulation ideas') }}</button>
        </template>
        <ResearchValue v-else :value="data.payload" :zh="zh" />
      </template>
    </template>
  </div>
</template>
