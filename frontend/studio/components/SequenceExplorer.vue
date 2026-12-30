<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { X, Upload, Search, RotateCcw, Download, ExternalLink, LoaderCircle, FileCheck2, ChevronLeft, ChevronRight } from './icons';
import { checkedAnnotations, coordinateLabel, selectionLabel, strandLabel } from '../lib/sequence-coordinates';
import type { SequenceAnnotation } from '../lib/sequence-coordinates';
import SequenceRecordLink from './SequenceRecordLink.vue';
import '../styles/sequence-explorer.css';

const props = defineProps<{ threadId: string; targetId: string; constructVersion?: number; decisionReview?: Record<string, any>; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ close: []; uploaded: []; updated: []; version: [version: number]; discuss: [text: string] }>();
const dialog = ref<HTMLDialogElement>(), host = ref<HTMLElement>(), fileInput = ref<HTMLInputElement>();
const packet = ref<Record<string, any> | null>(null), construct = ref<Record<string, any> | null>(null), files = ref<Record<string, any>[]>([]);
const loading = ref(false), error = ref(''), fileId = ref(''), mode = ref<'circular' | 'linear' | 'both'>('both'), zoom = ref(50), showComplement = ref(true);
const uploading = ref(false);
const readOnly = computed(() => !!props.constructVersion);
const sequenceQuery = ref(''), searchTerm = ref(''), searchError = ref(''), searchCount = ref(0), featureQuery = ref(''), chosenFeatureId = ref('');
const searchResults = ref<{ start: number; end: number; direction: number }[]>([]), matchIndex = ref(-1);
let focusSearch = false;
const selection = ref<{ start: number; end: number; clockwise?: boolean } | undefined>(), selectedLabel = ref('');
const hover = ref<{ annotation: SequenceAnnotation; x: number; y: number } | null>(null);
const annotations = ref<SequenceAnnotation[]>([]);
let canvas: ReturnType<typeof import('./SequenceCanvas').sequenceCanvas> | undefined;
let makeCanvas: typeof import('./SequenceCanvas').sequenceCanvas | undefined;
let controller: AbortController | undefined, requestId = 0;
const record = computed(() => packet.value?.record);
const displayName = computed(() => packet.value?.example_only ? `pUC19 · ${record.value.record_id}` : record.value?.name || record.value?.record_id);
const features = computed(() => (record.value?.features || []).filter((f: any) => f.type !== 'source' && (!featureQuery.value || `${f.label} ${f.type}`.toLowerCase().includes(featureQuery.value.toLowerCase()))));
const chosen = computed(() => record.value?.features.find((f: any) => f.id === chosenFeatureId.value));
const omissions = computed(() => (packet.value?.omitted_segments.length || 0) + (record.value?.unresolved_features?.length || 0));
const choiceReview = computed(() => readOnly.value ? construct.value?.decision_review : props.decisionReview || construct.value?.decision_review);
const concept = computed(() => construct.value?.payload?.expression_concept);
const candidateAssociations = computed(() => Object.entries(record.value?.candidate_associations || {}) as [string, Record<string, any>[]][]);
const storageKey = `ampilot.sequence.${props.threadId}.${props.targetId}`;

async function json(url: string, init: RequestInit = {}) {
  const response = await fetch(url, { ...init, signal: controller?.signal });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || t('无法打开该序列文件。', 'The sequence file could not be opened.'));
  return data;
}
function clearCanvas() { canvas?.destroy(); canvas = undefined; }
async function load(id: string, example = false) {
  const serial = ++requestId; controller?.abort(); const current = new AbortController(); controller = current;
  const timer = setTimeout(() => current.abort(), 25000);
  clearCanvas(); packet.value = null; annotations.value = []; error.value = ''; loading.value = true;
  chosenFeatureId.value = ''; selection.value = undefined; selectedLabel.value = ''; hover.value = null;
  try {
    const suffix = construct.value ? `?construct_id=${encodeURIComponent(props.targetId)}&construct_version=${construct.value.version}` : '';
    const data = await json(example ? '/api/studio/sequence-examples/puc19' : `/api/studio/threads/${props.threadId}/files/${id}/sequence-view${suffix}`);
    if (serial !== requestId) return;
    annotations.value = checkedAnnotations(data); packet.value = data; fileId.value = example ? '' : id;
    mode.value = data.record.topology === 'circular' ? (window.innerWidth < 900 ? 'circular' : 'both') : 'linear';
    searchTerm.value = ''; sequenceQuery.value = ''; searchCount.value = 0; searchResults.value = []; matchIndex.value = -1; focusSearch = false; searchError.value = ''; featureQuery.value = ''; zoom.value = 50;
    if (!example && !readOnly.value) { try { localStorage.setItem(storageKey, id); } catch { /* Viewing also works without browser storage. */ } }
    await nextTick();
    const module = await import('./SequenceCanvas');
    if (serial !== requestId || !host.value) return;
    makeCanvas = module.sequenceCanvas;
    canvas = makeCanvas(host.value, message => error.value = message);
    render();
  } catch (e: any) { if (serial === requestId) error.value = e.name === 'AbortError' ? t('打开序列超时。请重试；原始文件已保留。', 'Opening the sequence timed out. Try again; the original file is preserved.') : e.message; }
  finally { clearTimeout(timer); if (serial === requestId) loading.value = false; }
}
function render() {
  if (!packet.value || !canvas) return;
  const selectedParts = chosenFeatureId.value ? annotations.value.filter(a => a.feature_id === chosenFeatureId.value) : [];
  canvas.render({ name: packet.value.example_only ? 'pUC19' : displayName.value, seq: packet.value.sequence, seqType: 'dna',
    annotations: annotations.value, primers: [], enzymes: [], translations: [],
    viewer: mode.value, zoom: { linear: zoom.value }, showComplement: showComplement.value, showIndex: true,
    disableExternalFonts: true, rotateOnScroll: true, style: { width: '100%', height: '100%' },
    selection: selection.value, highlights: selectedParts.map(a => ({ start: a.start, end: a.end, color: '#cec1ef' })),
    search: { query: searchTerm.value, mismatch: 0 }, onSearch: results => {
      searchResults.value = results; searchCount.value = results.length;
      if (focusSearch) { focusSearch = false; focusMatch(0); }
    },
    onSelection: value => {
      selectedLabel.value = selectionLabel(value, packet.value!.sequence.length);
      if (value.start != null && value.end != null && (selection.value?.start !== value.start || selection.value?.end !== value.end || selection.value?.clockwise !== value.clockwise)) selection.value = { start: value.start, end: value.end, clockwise: value.clockwise };
      if (value.type === 'ANNOTATION') chosenFeatureId.value = annotations.value.find(a => a.id === value.id || (a.name === value.name && a.start === value.start && a.end === value.end))?.feature_id || '';
      else chosenFeatureId.value = '';
    },
  });
}
watch([mode, zoom, showComplement, searchTerm, selection, chosenFeatureId], render);
function selectFeature(feature: Record<string, any>) {
  chosenFeatureId.value = feature.id;
  const parts = annotations.value.filter(a => a.feature_id === feature.id);
  const first = parts[0];
  selection.value = first ? { start: first.start, end: first.end } : undefined;
  selectedLabel.value = first ? parts.slice(0, 3).map(a => coordinateLabel(a.start, a.end)).join(' + ') + (parts.length > 3 ? '…' : '') + (parts.length > 1 ? t(` · 已绘制 ${parts.length} 段`, ` · ${parts.length} drawn segments`) : '') : t('坐标需要复核；该特征未被绘制。', 'Coordinates need review; this feature is not drawn.');
}
function inspectCandidate(match: Record<string, any>) {
  const feature = record.value?.features.find((f: any) => f.id === match.feature_id);
  if (feature) selectFeature(feature);
}
function discussSequence(feature?: Record<string, any>) {
  if (packet.value?.example_only) {
    emit('discuss', t(`请说明公开的pUC19 M77789.2参考示例中${feature ? `源注释 ${JSON.stringify({ label: feature.label, type: feature.type, location: feature.location })}` : '记录的来源注释'}。这不是我们的AMP构建体或已选定的载体。请区分原始注释所能确立的内容与推断的内容。`, `Explain the source annotation ${feature ? JSON.stringify({ label: feature.label, type: feature.type, location: feature.location }) : 'of the record'} in the public pUC19 M77789.2 reference example. This is not our AMP construct or a selected vector. Distinguish what the original annotation establishes from inference.`));
    return;
  }
  if (packet.value) {
    const focusZh = feature ? ` 请重点关注注释 ${JSON.stringify({ id: feature.id, label: feature.label, type: feature.type, location: feature.location, translation_status: feature.translation_status })}。` : '';
    const focusEn = feature ? ` Focus on annotation ${JSON.stringify({ id: feature.id, label: feature.label, type: feature.type, location: feature.location, translation_status: feature.translation_status })}.` : '';
    emit('discuss', t(`请审查我实际上传的GenBank附件 ${fileId.value}（${record.value.record_id}）${construct.value ? `，结合已保存的构建体 ${construct.value.id}（版本 ${construct.value.version}）` : ''}。${focusZh} 请使用我们的研究者备注与已记录的选择。请读取已保存的sequence_link，以区分研究者声明的参考DNA与被提议的候选构建体；仅在查看器中打开的文件尚未被关联。请说明相关证据、编码的候选匹配、不确定性以及我们需要共同决定的事项。请保留我已保存的文件与背景信息。不要仅凭该图谱推断成熟肽的释放、组装正确性或实验成功与否。`, `Review my actual GenBank attachment ${fileId.value} (${record.value.record_id})${construct.value ? ` in relation to saved construct ${construct.value.id}, version ${construct.value.version}` : ''}.${focusEn} Use our researcher notes and recorded choices. Read the saved sequence_link to distinguish researcher-declared reference DNA from a proposed candidate construct; a file merely opened in the viewer is not yet linked. Explain the relevant evidence, encoded candidate matches, uncertainty and what we should decide together. Preserve my saved file and context. Do not infer mature peptide release, assembly correctness or experimental success from the map alone.`));
  } else {
    emit('discuss', t(`请结合我实验室的经验与已记录的研究选择，帮我继续${construct.value ? `已保存的构建体 ${construct.value.id}` : '我们的构建体设计'}。请说明目前已知的信息，以及为了得到可信的交互式质粒图还缺少哪个实际的载体或构建体DNA。请帮我做出下一个有实质意义的选择，不要重复我已经做过的决定。不要臆造DNA图谱，也不要把pUC19当作我们的构建体。`, `Help me continue ${construct.value ? `saved construct ${construct.value.id}` : 'our construct design'} with my lab experience and recorded research choices. Explain what is already known and which actual vector or construct DNA is missing for a trustworthy interactive plasmid map. Help me make the next consequential choice without repeating decisions I have already made. Do not invent a DNA map or use pUC19 as our construct.`));
  }
}
function searchSequence() {
  const query = sequenceQuery.value.replace(/\s/g, '').toUpperCase();
  searchError.value = query && !/^[ACGTRYSWKMBDHVN]+$/.test(query) ? t('请使用DNA字母（包括IUPAC简并碱基代码）。', 'Use DNA letters (including IUPAC ambiguity codes).') : '';
  if (searchError.value) { searchTerm.value = ''; searchResults.value = []; searchCount.value = 0; matchIndex.value = -1; focusSearch = false; return; }
  if (query === searchTerm.value) { focusMatch(0); return; }
  focusSearch = !!query; matchIndex.value = -1; searchTerm.value = query;
}
function focusMatch(index: number) {
  if (!searchResults.value.length) { matchIndex.value = -1; return; }
  matchIndex.value = (index + searchResults.value.length) % searchResults.value.length;
  const match = searchResults.value[matchIndex.value];
  selection.value = { start: match.start, end: match.end, clockwise: true }; chosenFeatureId.value = '';
  selectedLabel.value = `${selectionLabel({ ...match, clockwise: true }, packet.value!.sequence.length)} · ${strandLabel(match.direction)}`;
}
function mapHover(event: PointerEvent) {
  const target = (event.target as Element).closest('[id^="ampilot-feature-"], [id^="la-vz-ampilot-feature-"]');
  const ident = target?.id.match(/ampilot-feature-\d+-part-\d+/)?.[0];
  const annotation = annotations.value.find(a => a.id === ident);
  if (!annotation || !host.value) { hover.value = null; return; }
  const box = host.value.getBoundingClientRect();
  hover.value = { annotation, x: Math.max(8, Math.min(event.clientX - box.left + 14, box.width - 290)), y: Math.max(8, event.clientY - box.top - 82) };
}
function resetView() {
  selection.value = undefined; selectedLabel.value = ''; chosenFeatureId.value = ''; hover.value = null;
  zoom.value = 50; featureQuery.value = ''; searchTerm.value = ''; sequenceQuery.value = ''; searchError.value = '';
  searchResults.value = []; searchCount.value = 0; matchIndex.value = -1; focusSearch = false;
  // SeqViz owns scroll/rotation state; recreate it to reset those as well.
  if (host.value && makeCanvas) { clearCanvas(); canvas = makeCanvas(host.value, message => error.value = message); render(); }
}
async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]; if (!file || uploading.value || readOnly.value) return;
  uploading.value = true;
  try {
    if (file.size > 8 * 1024 * 1024) throw new Error(t('请选择小于8MB的GenBank文件。', 'Please choose a GenBank file smaller than 8 MB.'));
    const response = await fetch(`/api/studio/threads/${props.threadId}/files`, { method: 'POST', headers: { 'X-AMPilot-Client': 'studio', 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' }, body: file });
    const result = await response.json(); if (!response.ok) throw new Error(result.detail || t('上传失败。', 'Upload failed.'));
    files.value.push(result); emit('uploaded'); await load(result.id);
  } catch (e: any) { error.value = e.message; }
  finally { uploading.value = false; if (fileInput.value) fileInput.value.value = ''; }
}
async function refreshConstruct() {
  construct.value = await json(`/api/studio/threads/${props.threadId}/research/${props.targetId}${props.constructVersion ? '?version=' + props.constructVersion : ''}`);
}
async function linked() {
  emit('updated');
  try {
    await refreshConstruct();
    const saved = construct.value?.payload.sequence_record?.attachment_id;
    if (saved) await load(saved);
    else { clearCanvas(); packet.value = null; fileId.value = ''; try { localStorage.removeItem(storageKey); } catch { /* Optional preference. */ } }
  } catch (e: any) { error.value = t(`关联已保存，但该视图未能刷新：${e.message}`, `The link was saved, but this view could not refresh: ${e.message}`); }
}
onMounted(async () => {
  dialog.value?.showModal(); loading.value = true;
  controller = new AbortController();
  try {
    const snapshot = await json(`/api/studio/threads/${props.threadId}`);
    files.value = snapshot.attachments.filter((f: any) => f.payload.format === 'genbank');
    if (props.targetId.startsWith('research_')) await refreshConstruct();
    let previous = ''; try { previous = localStorage.getItem(storageKey) || ''; } catch { /* Optional preference. */ }
    const wanted = props.targetId.startsWith('file_') ? props.targetId : construct.value?.payload?.sequence_record?.attachment_id || (!readOnly.value && construct.value?.payload.sequence_link?.role !== 'unlinked' ? previous : '');
    loading.value = false;
    if (wanted) await load(wanted);
  } catch (e: any) { error.value = e.message; loading.value = false; }
});
onBeforeUnmount(() => { ++requestId; controller?.abort(); clearCanvas(); dialog.value?.close(); });
</script>

<template>
  <Teleport to="body"><dialog ref="dialog" class="sequence-dialog" :aria-label="t('交互式质粒与序列查看器', 'Interactive plasmid and sequence viewer')" @cancel.prevent="emit('close')">
    <header class="sequence-header"><div><span class="sequence-eyebrow">{{ t('AMPilot · 序列工作区', 'AMPilot · Sequence workspace') }}</span><h2>{{ record ? displayName : construct ? t('构建体概念 · 未提供DNA', 'Construct concept · DNA not supplied') : t('打开一个序列记录', 'Open a sequence record') }}</h2></div><button class="icon-button" :aria-label="t('关闭序列查看器', 'Close sequence viewer')" @click="emit('close')"><X :size="20" /></button></header>
    <details v-if="!readOnly" class="sequence-files" :open="!construct?.payload.sequence_record"><summary>{{ t('文件与参考示例', 'Files & reference example') }} <span>{{ t('打开或比较另一条记录', 'Open or compare a different record') }}</span></summary><div class="sequence-sourcebar"><button v-if="packet && !packet.example_only" class="quiet" @click="discussSequence()">{{ t('一起审查这条记录', 'Review this record together') }}</button><button class="quiet" @click="fileInput?.click()" :disabled="loading || uploading"><Upload :size="15" />{{ t('打开GenBank文件', 'Open GenBank file') }}</button><select v-if="files.length" :disabled="loading || uploading" :value="fileId" :aria-label="t('选择已保存的序列文件', 'Choose a saved sequence file')" @change="load(($event.target as HTMLSelectElement).value)"><option value="" disabled>{{ t('已保存的序列文件', 'Saved sequence files') }}</option><option v-for="file in files" :key="file.id" :value="file.id">{{ file.name }}</option></select><button class="text-button" :disabled="loading || uploading" @click="load('', true)">{{ t('查看pUC19参考示例', 'Explore pUC19 reference example') }}</button><a v-if="packet?.download_url" :href="packet.download_url" class="text-button" download><Download :size="14" />{{ t('原始GenBank', 'Original GenBank') }}</a></div></details>
    <input v-if="!readOnly" ref="fileInput" type="file" class="visually-hidden" accept=".gb,.gbk,.genbank" :aria-label="t('上传GenBank用于序列查看', 'Upload GenBank for sequence viewing')" @change="upload">
    <section v-if="choiceReview?.status === 'needs_review'" class="construct-choice-review" :aria-label="t('构建体决策需要复核', 'Construct decision needs review')"><strong>{{ t('研究者选择已变更', 'Researcher choice changed') }}</strong><p>{{ choiceReview.message }}</p><button class="text-button" @click="discussSequence()">{{ t('一起重新审视这个构建体', 'Revisit this construct together') }}</button></section>
    <SequenceRecordLink v-if="construct" :thread-id="threadId" :construct="construct" :record="record || null" :file-id="fileId" :example="!!packet?.example_only" :read-only="readOnly" :zh="zh" @updated="linked" @version="emit('version', $event)" @discuss="emit('discuss', $event)" />
    <p v-if="error" class="sequence-error" role="alert">{{ error }}</p>
    <div v-if="uploading && !loading" class="sequence-loading" role="status"><LoaderCircle :size="22" class="spin" />{{ t('正在保存你的原始GenBank文件…', 'Saving your original GenBank file…') }}</div>
    <div v-if="loading" class="sequence-loading" role="status"><LoaderCircle :size="22" class="spin" />{{ t('正在读取原始序列并核对特征坐标…', 'Reading the original sequence and checking feature coordinates…') }}</div>
    <template v-if="packet">
      <div v-if="packet.example_only" class="sequence-example"><strong>{{ t('参考示例 · 非你的AMP构建体', 'Reference example · not your AMP construct') }}</strong><span>{{ packet.example_notice }}</span><a :href="packet.reference.source_url" target="_blank" rel="noopener noreferrer">NCBI {{ packet.reference.accession }} <ExternalLink :size="12" /></a></div>
      <div class="sequence-facts"><span>{{ record.length_bp.toLocaleString() }} bp</span><span>{{ record.topology === 'circular' ? t('环状 — 记录于文件中', 'Circular — recorded in file') : record.topology === 'linear' ? t('线性 — 记录于文件中', 'Linear — recorded in file') : t('拓扑结构未指定 — 按线性视图显示', 'Topology unspecified — linear view') }}</span><span><FileCheck2 :size="14" />{{ t('文件校验和匹配', 'File checksum matches') }}</span><span>{{ t(`${annotations.length} 个精确特征片段`, `${annotations.length} exact feature segments`) }}</span><a v-if="packet.download_url" :href="packet.download_url" class="text-button" download><Download :size="12" />{{ t('原始GenBank', 'Original GenBank') }}</a></div>
      <section v-if="!packet.example_only && candidateAssociations.length && construct?.payload.sequence_record?.attachment_id !== fileId" class="sequence-candidate-links" :aria-label="t('候选序列关联', 'Candidate sequence associations')"><strong>{{ t('本记录中的AMP候选', 'Our AMP candidates in this record') }}</strong><div v-for="[id, matches] in candidateAssociations" :key="id"><span>{{ id }}</span><button v-for="(match, i) in matches" :key="i" class="text-button" @click="inspectCandidate(match)">{{ t('查看编码区域', 'Inspect encoded region') }} {{ matches.length > 1 ? i + 1 : '' }}</button><small v-if="!matches.length">{{ t('在已标注的CDS特征中未找到翻译匹配。', 'No translated match found in the annotated CDS features.') }}</small></div><p>{{ t('这些只是序列关联。成熟肽的释放与活性仍未经验证。', 'These are sequence associations. Mature peptide release and activity remain unverified.') }}</p></section><div class="sequence-toolbar"><div class="sequence-modes" :aria-label="t('序列视图模式', 'Sequence view mode')"><button v-if="record.topology === 'circular'" :aria-pressed="mode === 'circular'" @click="mode = 'circular'">{{ t('环状', 'Circular') }}</button><button :aria-pressed="mode === 'linear'" @click="mode = 'linear'">{{ t('线性', 'Linear') }}</button><button v-if="record.topology === 'circular'" :aria-pressed="mode === 'both'" @click="mode = 'both'">{{ t('联动视图', 'Linked views') }}</button></div><label v-if="mode !== 'circular'" class="sequence-zoom">{{ t('序列缩放', 'Sequence zoom') }}<input v-model.number="zoom" type="range" min="0" max="100" :aria-label="t('序列缩放', 'Sequence zoom')"></label><label class="sequence-complement"><input v-model="showComplement" type="checkbox">{{ t('互补链', 'Complement') }}</label><button class="icon-button" :aria-label="t('重置序列视图', 'Reset sequence view')" @click="resetView"><RotateCcw :size="15" /></button><form @submit.prevent="searchSequence"><Search :size="14" /><input v-model="sequenceQuery" :aria-label="t('查找DNA序列', 'Find a DNA sequence')" :placeholder="t('查找DNA序列', 'Find DNA sequence')"><button type="submit">{{ t('查找', 'Find') }}</button></form><div v-if="searchTerm" class="sequence-search-results" aria-live="polite"><small>{{ searchCount ? (matchIndex + 1) + ' / ' + searchCount : t('0 个匹配', '0 matches') }}</small><button v-if="searchCount > 1" class="icon-button" :aria-label="t('上一个匹配', 'Previous sequence match')" @click="focusMatch(matchIndex - 1)"><ChevronLeft :size="14" /></button><button v-if="searchCount > 1" class="icon-button" :aria-label="t('下一个匹配', 'Next sequence match')" @click="focusMatch(matchIndex + 1)"><ChevronRight :size="14" /></button></div></div>
      <p v-if="searchError" class="sequence-error">{{ searchError }}</p>
      <div class="sequence-body"><section class="sequence-map-area"><div class="sequence-map-wrap"><div ref="host" class="sequence-canvas" @pointermove="mapHover" @pointerleave="hover = null"></div><div v-if="hover" class="sequence-hover" :style="{ left: hover.x + 'px', top: hover.y + 'px' }"><strong>{{ hover.annotation.name }}</strong><span>{{ coordinateLabel(hover.annotation.start, hover.annotation.end) }} · {{ strandLabel(hover.annotation.direction) }}</span><small>{{ t('来源：', 'Source: ') }}{{ record.filename }}</small></div></div><p class="sequence-selection" aria-live="polite">{{ selectedLabel || t('点击一个特征，或在碱基上拖动以查看某个区域。在圆图上滚动可以旋转它。', 'Click a feature or drag over bases to inspect a region. Scroll over the circle to rotate it.') }}</p><p class="sequence-caption">{{ t('图谱几何形状遵循原始DNA坐标。注释描述的是来源记录本身，并不能验证表达情况或生物学功能。', 'Map geometry follows the original DNA coordinates. An annotation describes the source record; it does not validate expression or biological function.') }}</p><details v-if="omissions" class="sequence-omissions"><summary>{{ t(`${omissions} 个不确定或外部注释片段未被绘制`, `${omissions} uncertain or external annotation segments are not drawn`) }}</summary><p v-for="(item, i) in packet.omitted_segments" :key="i">{{ item.label }} · {{ item.reason }}</p><p v-for="(item, i) in record.unresolved_features" :key="'u' + i">{{ item.type }} · {{ item.note }}</p></details></section>
        <aside class="sequence-feature-panel"><label class="sequence-feature-search">{{ t('注释', 'Annotations') }}<input v-model="featureQuery" :placeholder="t('按名称或类型筛选', 'Filter by name or type')" :aria-label="t('筛选序列注释', 'Filter sequence annotations')"></label><div class="sequence-feature-list"><button v-for="feature in features" :key="feature.id" :class="{ selected: chosenFeatureId === feature.id }" :title="feature.label + ' · ' + feature.location" @click="selectFeature(feature)"><strong><i class="sequence-feature-swatch" :style="{ background: feature.color }"></i>{{ feature.label }}</strong><small>{{ feature.type }} · {{ strandLabel(feature.strand) }}</small></button></div><div v-if="chosen" class="sequence-feature-detail"><h3>{{ chosen.label }}</h3><p>{{ chosen.type }} · {{ strandLabel(chosen.strand) }}</p><ul><li v-for="(segment, i) in chosen.segments" :key="i">{{ segment.coordinate_status === 'between_base' ? t(`位于碱基 ${segment.start_bp}^${segment.start_bp === record.length_bp && record.topology === 'circular' ? 1 : segment.start_bp + 1} 之间`, `Between bases ${segment.start_bp}^${segment.start_bp === record.length_bp && record.topology === 'circular' ? 1 : segment.start_bp + 1}`) : coordinateLabel(segment.start_bp, segment.end_bp) }} <span v-if="segment.coordinate_status === 'between_base'">{{ t('· 位点，未绘制区间', '· site, no interval drawn') }}</span><span v-else-if="segment.coordinate_status !== 'exact'">{{ t('· 边界不确定', '· uncertain boundary') }}</span><span v-if="segment.external_reference">{{ t('· 外部', '· external') }} {{ segment.external_reference }}</span></li></ul><p class="subtle">{{ t('显示的坐标从1开始计数，包含端点；每个拼接片段单独列出。', 'Displayed coordinates are 1-based, inclusive; each joined segment is listed separately.') }}</p><dl><template v-for="(values, key) in chosen.notes" :key="key"><dt>{{ key }}</dt><dd>{{ (values as string[]).join('; ') }}</dd></template></dl><p v-if="chosen.translation_status">{{ t('CDS检查：', 'CDS check: ') }}{{ chosen.translation_status.replaceAll('_', ' ') }}</p><p v-if="chosen.translation_qualifier_agrees === false" class="sequence-translation-warning">{{ t('文件中提供的蛋白翻译与根据DNA重新计算得到的翻译不一致。使用该注释前请先复核。', 'The file’s supplied protein translation disagrees with the translation recomputed from its DNA. Review this annotation before using it.') }}</p><p v-for="note in chosen.cds_integrity_notes || []" :key="note">{{ note }}</p><p v-for="match in chosen.candidate_matches || []" :key="match.candidate_id">{{ match.candidate_id }} · {{ match.match_status.replaceAll('_', ' ') }}{{ t('。成熟肽的释放仍未经验证。', '. Mature peptide release remains unverified.') }}</p><p v-if="chosen.label_source === 'note'" class="subtle">{{ t('该标签是原始注释的note字段内容，其特征类型未被重新分类。', 'The label is the original annotation note. Its feature type has not been reclassified.') }}</p><small>{{ t('来源注释：', 'Source annotation: ') }}{{ record.filename }} · {{ record.record_id }}</small><button class="quiet full-width sequence-discuss" @click="discussSequence(chosen)">{{ t('讨论这个特征', 'Discuss this feature') }}</button></div></aside>
      </div>
      <footer class="sequence-footer"><details><summary>{{ t('序列来源与检查', 'Sequence provenance & checks') }}</summary><p>{{ record.provenance }}</p><p>{{ t('原始记录：', 'Original record: ') }}{{ record.name }} · {{ record.record_id }}</p><p>{{ t('文件 SHA-256：', 'File SHA-256: ') }}<code>{{ packet.file_sha256 }}</code></p><p>{{ t('DNA SHA-256：', 'DNA SHA-256: ') }}<code>{{ packet.sequence_sha256 }}</code></p><p v-if="record.ambiguous_bases">{{ t('原始DNA包含简并碱基代码；这些代码已被保留。', 'The original DNA includes ambiguity codes; these are preserved.') }}</p><p>{{ t('特征位置、方向与边界均读取自文件本身。查看器不会额外添加启动子、复制起点、标记或编码区。', 'Feature locations, direction and boundaries are read from the file. No promoter, origin, marker or coding region is added by the viewer.') }}</p></details><a href="https://github.com/Lattice-Automation/seqviz" target="_blank" rel="noopener noreferrer">{{ t('查看器：SeqViz · MIT', 'Viewer: SeqViz · MIT') }}</a></footer>
    </template>
    <section v-else-if="!loading" class="sequence-empty"><div class="sequence-empty-mark"><FileCheck2 :size="32" /></div><h3>{{ t('可信的图谱始于真实的DNA。', 'A trustworthy map starts with the actual DNA.') }}</h3><p>{{ readOnly ? t('这个已保存的版本没有关联DNA记录。打开当前审查以添加文件。', 'This saved version has no linked DNA record. Open the current review to add a file.') : t('打开你的载体或构建体文件，以查看其精确序列、注释、方向与候选匹配。当你想将其纳入本设计时，保存一个序列关联。', 'Open your vector or construct file to inspect its exact sequence, annotations, directions and candidate matches. Save a sequence link when you want to include it in this design.') }}</p><div v-if="concept" class="sequence-known"><h4>{{ choiceReview?.status === 'needs_review' ? t('更早的研究选择 · 需要复核', 'Earlier research choice · Needs review') : t('已记录的研究选择', 'Recorded research choice') }}</h4><p>{{ concept.affinity_tag }} · {{ concept.fusion_partner }} · {{ concept.candidate_ids.join(', ') }}</p><small>{{ t('这是一个表达构想，尚未分配DNA位置。', 'This is an expression concept. It has no assigned DNA positions.') }}</small></div><p class="subtle">{{ t('pUC19示例让你可以用一条公开序列体验交互式查看器，它并不为你的项目选择载体。', 'The pUC19 example lets you try the interactive viewer using a public sequence. It does not select a vector for your project.') }}</p><div v-if="!readOnly" class="sequence-empty-actions"><button class="primary" :disabled="loading || uploading" @click="fileInput?.click()"><Upload :size="16" />{{ t('打开实际的GenBank文件', 'Open the actual GenBank file') }}</button><button class="quiet" @click="discussSequence()">{{ t('一起规划这个构建体', 'Plan the construct together') }}</button></div></section>
  </dialog></Teleport>
</template>
