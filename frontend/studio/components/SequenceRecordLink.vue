<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Save, History, Check, ArrowUpRight } from './icons';
import '../styles/sequence-record-link.css';

type Row = Record<string, any>;
const props = defineProps<{ threadId: string; construct: Row; record: Row | null; fileId: string; example: boolean; readOnly: boolean; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ updated: []; version: [version: number]; discuss: [text: string] }>();
const link = computed(() => props.construct.payload.sequence_link);
const linkedFile = computed(() => props.construct.payload.sequence_record);
const isLinked = computed(() => !!props.fileId && linkedFile.value?.attachment_id === props.fileId && !props.example);
const candidates = computed(() => props.construct.payload.candidate_identities || []);
const canLink = computed(() => !props.readOnly && !props.example && !!props.record && ['recombinant_expression', 'both'].includes(props.construct.payload.route));
const editing = ref(false), saving = ref(false), error = ref(''), feedback = ref(''), history = ref<Row[]>([]), historyOpen = ref(false);
const conflict = ref<Row | null>(null), latest = ref<Row | null>(null), pending = ref<Row | null>(null);
const draft = ref<Row>({ role: '', target_candidate_ids: [], note: '', attachment_id: null, filename: '', client_id: '', version: 0, base_revision: 0 });
const key = `ampilot.sequence-link.${props.threadId}.${props.construct.id}`;
let controller = new AbortController();
const activeDecisions = computed(() => (conflict.value?.decisions || []).filter((d: Row) => !d.revoked));
const latestDirection = computed(() => [...(conflict.value?.messages || [])].reverse().find((m: Row) => m.role === 'user')?.text || '');
const activeNotes = computed(() => (conflict.value?.researcher_notes || []).filter((n: Row) => n.status === 'active'));
const wrongFile = computed(() => editing.value && draft.value.role !== 'unlinked' && (props.example || draft.value.attachment_id !== props.fileId));
const valid = computed(() => draft.value.role && !wrongFile.value && (draft.value.role !== 'candidate_construct' || draft.value.target_candidate_ids.length > 0));
const roleName = (role?: string) => ((props.zh ? { candidate_construct: '待审查的候选构建体', backbone_reference: '骨架 / 参考DNA', unlinked: '序列关联已移除', unconfirmed: '文件角色尚未确认' } : { candidate_construct: 'Candidate construct for review', backbone_reference: 'Backbone / reference DNA', unlinked: 'Sequence link removed', unconfirmed: 'File role not yet confirmed' }) as Record<string, string>)[role || ''] || t('已提供的序列', 'Supplied sequence');
const candidateStatus = (id: string) => {
  const matches = props.record?.candidate_associations?.[id] || [];
  if (!matches.length) return t('在已标注的CDS翻译中未找到匹配', 'No match in annotated CDS translations');
  if (matches.length > 1) return t(`${matches.length} 个编码区域 · 请核实目标拷贝`, `${matches.length} encoded regions · review intended copy`);
  const feature = props.record?.features.find((f: Row) => f.id === matches[0].feature_id);
  return !['complete_translation_match', 'contained_in_translated_feature'].includes(matches[0].match_status) || feature?.translation_qualifier_agrees === false ? t('翻译部分匹配或存在冲突 · 需要复核', 'Partial or conflicting translation · needs review') : t('已在经过核实的CDS翻译中找到', 'Found in a checked CDS translation');
};
function persist() {
  try {
    if (editing.value) localStorage.setItem(key, JSON.stringify({ draft: draft.value, pending: pending.value }));
    else localStorage.removeItem(key);
  } catch { /* The form remains usable without browser storage. */ }
}
watch([draft, pending], persist, { deep: true });
watch(() => draft.value.role, role => { if (role !== 'candidate_construct') draft.value.target_candidate_ids = []; });
async function request(path: string, body?: Row) {
  const response = await fetch(`/api/studio/threads/${props.threadId}${path}`, { signal: controller.signal, ...(body ? {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: JSON.stringify(body),
  } : {}) });
  const data = await response.json();
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === 'string' ? data.detail : t('无法保存该序列关联。', 'The sequence link could not be saved.')), { status: response.status });
  return data;
}
async function loadHistory() {
  try { history.value = (await request(`/constructs/${props.construct.id}/sequence-history`)).versions; }
  catch (e: any) { if (e.name !== 'AbortError') error.value = e.message; }
}
onMounted(() => {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (!props.readOnly && saved?.draft && typeof saved.draft.note === 'string' && Array.isArray(saved.draft.target_candidate_ids)) {
      draft.value = saved.draft; pending.value = saved.pending || null; editing.value = true;
      feedback.value = pending.value ? t('之前的保存操作需要核实。可以安全地重试同一请求。', 'A previous save needs checking. Retry the same request safely.') : t('你未完成的序列关联草稿已恢复。', 'Your unfinished sequence-link draft was restored.');
    }
  } catch { /* Ignore invalid drafts. */ }
  loadHistory();
});
onBeforeUnmount(() => controller.abort());
function edit(unlink = false) {
  if (props.readOnly || saving.value) return;
  const same = isLinked.value && link.value;
  draft.value = { role: unlink ? 'unlinked' : same && link.value.role !== 'unconfirmed' ? link.value.role : '',
    target_candidate_ids: !unlink && same ? [...(link.value.target_candidate_ids || [])] : [],
    note: !unlink && same ? link.value.note || '' : '', attachment_id: unlink ? null : props.fileId,
    filename: unlink ? linkedFile.value?.filename : props.record?.filename,
    client_id: crypto.randomUUID(), version: props.construct.version, base_revision: props.construct.research_revision };
  pending.value = null; conflict.value = null; latest.value = null; editing.value = true; error.value = ''; feedback.value = ''; persist();
}
function discard() { if (saving.value || pending.value) return; editing.value = false; error.value = ''; conflict.value = null; persist(); }
function acceptContext() {
  if (!latest.value || !conflict.value) return;
  draft.value.version = latest.value.version; draft.value.base_revision = conflict.value.thread.revision;
  draft.value.client_id = crypto.randomUUID(); conflict.value = null; latest.value = null; error.value = '';
  feedback.value = t('你的文件、角色与备注均未改变。保存前请先复核。', 'Your file, role and note are unchanged. Review them before saving.');
}
async function save() {
  if (saving.value || props.readOnly || (!pending.value && !valid.value)) return;
  saving.value = true; error.value = ''; feedback.value = '';
  if (!pending.value) {
    const { filename, ...body } = draft.value;
    pending.value = body;
  }
  persist();
  controller.abort(); controller = new AbortController(); const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const result = await request(`/constructs/${props.construct.id}/sequence-link`, pending.value);
    editing.value = false; pending.value = null; conflict.value = null; persist();
    feedback.value = t(`已保存为构建体版本 ${result.version}。已有报告已被标记为需要复核。`, `Saved as construct version ${result.version}. Existing reports are marked for review.`);
    emit('updated'); await loadHistory();
  } catch (e: any) {
    if (e.status && e.status < 500) { pending.value = null; draft.value.client_id = crypto.randomUUID(); }
    error.value = pending.value ? t('保存结果不确定。请检查保存状态，以便安全地重试同一请求。', 'The save result is uncertain. Check save status to retry the exact request safely.') : e.message;
    if (e.status === 409) {
      try {
        const [item, snapshot] = await Promise.all([request(`/research/${props.construct.id}`), request('')]);
        latest.value = item; conflict.value = snapshot; error.value = t('你的草稿已保留。保存前请先查看下方更新后的设计。', 'Your draft is preserved. Review the newer design below before saving.');
      } catch { error.value += t(' 无法加载当前上下文；请在重新连接后再次尝试保存。', ' Current context could not be loaded; try saving again after reconnecting.'); }
    }
  } finally { clearTimeout(timer); saving.value = false; }
}
function discussLink() {
  emit('discuss', t(`请审查已保存的构建体 ${props.construct.id}（版本 ${props.construct.version}），包括其sequence_link与我的备注。请区分研究者声明的文件角色、精确的候选翻译关联、注释问题与仍然未知的事项。请说明哪些检查会影响我们当前的决策。不要仅凭DNA匹配推断组装正确性、成熟肽释放或生物学表现。`, `Review saved construct ${props.construct.id}, version ${props.construct.version}, including its sequence_link and my note. Separate the researcher-declared file role, exact candidate translation associations, annotation issues and remaining unknowns. Explain which checks affect our current decisions. Do not infer assembly correctness, mature release or biological performance from a DNA match.`));
}
</script>

<template>
  <section class="sequence-record-link" :aria-label="t('与本设计的序列关联', 'Sequence link to this design')">
    <div class="sequence-link-heading"><div><span class="sequence-link-kicker">{{ t('设计记录', 'Design record') }} · v{{ construct.version }}</span><strong>{{ readOnly ? t('已保存版本 · 只读', 'Saved version · read-only') : isLinked ? t('已保存到该构建体', 'Saved to this construct') : linkedFile && !record ? t('已保存的DNA记录', 'Saved DNA record') : linkedFile ? t('该构建体已保存了另一份不同的DNA记录', 'A different DNA record is saved to this construct') : t('该构建体尚未保存DNA记录', 'No DNA record saved to this construct') }}</strong><span v-if="linkedFile" class="sequence-link-source">{{ linkedFile.filename }} · {{ roleName(link?.role) }}</span></div><div class="sequence-link-actions"><button v-if="readOnly" class="quiet" @click="emit('version', 0)">{{ t('打开当前审查', 'Open current review') }}<ArrowUpRight :size="14" /></button><button v-else-if="canLink && !editing" class="quiet" @click="edit()"><Save :size="14" />{{ isLinked ? t('编辑序列关联', 'Edit sequence link') : t('关联这条序列', 'Link this sequence') }}</button><button v-if="history.length > 1" class="text-button" :aria-expanded="historyOpen" @click="historyOpen = !historyOpen"><History :size="14" />{{ t('历史', 'History') }} · {{ history.length }}</button></div></div>
    <p v-if="!isLinked && record && !example && !readOnly" class="sequence-link-hint">{{ t('你正在预览这个文件。保存关联即可将其纳入设计与后续报告。', 'You are previewing this file. Save a link to include it in the design and future reports.') }}</p>
    <p v-if="feedback" class="input-feedback" role="status">{{ feedback }}</p><p v-if="error" class="input-error" role="alert">{{ error }}</p>
    <form v-if="editing && !readOnly" class="sequence-link-form" @submit.prevent="save">
      <fieldset :disabled="saving || !!pending"><legend>{{ draft.role === 'unlinked' ? t('移除已保存的序列关联', 'Remove the saved sequence link') : t('这段DNA与你的设计是什么关系？', 'How does this DNA relate to your design?') }}</legend><p class="sequence-link-filename">{{ draft.filename }}</p>
        <label v-if="draft.role !== 'unlinked'">{{ t('文件角色', 'File role') }}<select v-model="draft.role" required><option value="" disabled>{{ t("选择该文件的角色", "Choose the file's role") }}</option><option value="candidate_construct">{{ t('待审查的候选构建体', 'Candidate construct for review') }}</option><option value="backbone_reference">{{ t('骨架 / 参考DNA', 'Backbone / reference DNA') }}</option></select></label>
        <p v-if="draft.role === 'backbone_reference'" class="sequence-link-hint">{{ t('骨架可以为讨论提供参考。关联它并不代表AMP插入片段已经存在，也不代表已采用某条生产路线。', 'A backbone can guide the discussion. Linking it does not claim the AMP insert is present or adopt a production route.') }}</p>
        <fieldset v-if="draft.role === 'candidate_construct'" class="sequence-link-candidates"><legend>{{ t('这个构建体打算编码哪些候选？', 'Which candidates is this construct intended to encode?') }}</legend><label v-for="candidate in candidates" :key="candidate.candidate_id"><input v-model="draft.target_candidate_ids" type="checkbox" :value="candidate.candidate_id"><span>{{ candidate.candidate_id }}<small>{{ candidateStatus(candidate.candidate_id) }}</small></span></label><p v-if="!candidates.length">{{ t('这项审查中没有已验证的候选身份。请先返回候选评估，再关联候选构建体。', 'This review has no verified candidate identities. Return to the candidate evaluation before linking a candidate construct.') }}</p><p class="sequence-link-hint">{{ t('未匹配或不完整的翻译会一直被标记为需要复核。保存并不代表该构建体已通过验证。', 'Unmatched or incomplete translations stay flagged for review. Saving does not validate the construct.') }}</p></fieldset>
        <p v-if="draft.role === 'unlinked'" class="sequence-link-hint">{{ t('已上传的文件与更早的版本仍然可用。当前审查会回退到其表达构想。', 'The uploaded file and earlier versions remain available. The current review will return to its expression concept.') }}</p>
        <label>{{ t('你的背景信息', 'Your context') }} <span class="subtle">{{ t('可选', 'Optional') }}</span><textarea v-model="draft.note" maxlength="1500" rows="3" :placeholder="t('这份记录来自哪里？目前已确认了什么，我们还需要一起核实什么？', 'Where did this record come from? What is already confirmed, and what should we check together?')"></textarea></label>
      </fieldset>
      <p v-if="wrongFile" class="input-error">{{ t(`你现在正在查看另一个文件。请重新打开 ${draft.filename} 以完成这份草稿，或者在关联新文件前先丢弃草稿。`, `You are now viewing a different file. Reopen ${draft.filename} to finish this draft, or discard it before linking the new file.`) }}</p>
      <section v-if="conflict" class="sequence-link-conflict" :aria-label="t('更新后的构建体上下文', 'Updated construct context')"><h4>{{ t('已保存的设计已发生变化', 'The saved design has changed') }}</h4><p>{{ t('当前构建体：版本', 'Current construct: version') }} {{ latest?.version }} · {{ latest?.payload.sequence_record?.filename || t('未关联DNA记录', 'No linked DNA record') }}</p><p v-if="latest?.payload.sequence_link">{{ t('当前文件角色：', 'Current file role: ') }}{{ roleName(latest.payload.sequence_link.role) }}<br><span v-if="latest.payload.sequence_link.target_candidate_ids.length">{{ t('目标候选：', 'Intended candidates: ') }}{{ latest.payload.sequence_link.target_candidate_ids.join(', ') }}<br></span>{{ t('当前已保存的背景信息：', 'Current saved context: ') }}{{ latest.payload.sequence_link.note || t('未记录', 'None recorded') }}</p><details v-if="latestDirection"><summary>{{ t('最新的研究方向', 'Latest research direction') }}</summary><p>{{ latestDirection }}</p></details><details v-for="decision in activeDecisions" :key="decision.id"><summary>{{ decision.title }}</summary><p>{{ decision.payload.answer || decision.payload.rationale }}</p></details><details v-for="note in activeNotes" :key="note.id"><summary>{{ note.title }} · v{{ note.version }}</summary><p>{{ note.text }}</p></details><button type="button" class="quiet" @click="acceptContext">{{ t('我已查看更新后的上下文', 'I reviewed the updated context') }}</button></section>
      <p class="sequence-link-hint">{{ t('保存会创建一个新版本，暂停过时的回复，并将现有报告标记为需要复核。', 'Saving preserves a new version, pauses outdated responses and marks existing reports for review.') }}</p><div class="sequence-link-actions"><button type="submit" class="primary" :disabled="saving || !!conflict || (!pending && !valid)"><Save :size="14" />{{ saving ? t('正在保存…', 'Saving…') : pending ? t('检查保存状态', 'Check save status') : draft.role === 'unlinked' ? t('移除关联', 'Remove link') : t('保存序列关联', 'Save sequence link') }}</button><button v-if="!pending" type="button" class="text-button" :disabled="saving" @click="discard">{{ t('丢弃草稿', 'Discard draft') }}</button></div>
    </form>
    <template v-if="!editing && isLinked && link?.review">
      <details class="sequence-link-review" :open="link.review_status === 'needs_review'"><summary><strong>{{ link.role === 'backbone_reference' ? t('用于讨论的骨架参考', 'Backbone reference for discussion') : link.review_status === 'sequence_matches' ? t('候选关联已核实', 'Candidate association checked') : t('序列需要复核', 'Sequence needs review') }}</strong><span> · {{ t('复核详情与你的背景信息', 'Review details & your context') }}</span></summary><p>{{ link.review.scope }}</p><ul v-if="link.review.annotation_issues.length"><li v-for="issue in link.review.annotation_issues" :key="issue">{{ issue }}</li></ul><div v-for="check in link.review.candidate_checks" :key="check.candidate_id" class="sequence-link-check"><Check v-if="check.status === 'sequence_match'" :size="14" /><span><strong>{{ check.candidate_id }}</strong> · {{ check.message }}</span></div><details><summary>{{ t('这个文件不能证明的内容', 'What this file does not establish') }}</summary><ul><li v-for="check in link.review.remaining_checks" :key="check">{{ check }}</li></ul></details><p v-if="link.note" class="sequence-link-user-note"><strong>{{ t('你的背景信息', 'Your context') }}</strong><br>{{ link.note }}</p>
      <div class="sequence-link-actions"><button class="text-button" @click="discussLink">{{ t('讨论这次序列复核', 'Discuss this sequence review') }}</button><button v-if="!readOnly" class="text-button" @click="edit(true)">{{ t('移除关联', 'Remove link') }}</button></div></details>
    </template>
    <section v-if="historyOpen" class="sequence-link-history" :aria-label="t('构建体序列历史', 'Construct sequence history')"><h4>{{ t('已保存的构建体版本', 'Saved construct versions') }}</h4><article v-for="entry in history" :key="entry.version"><div><strong>{{ t('版本', 'Version') }} {{ entry.version }}</strong><small>{{ new Date(entry.created).toLocaleString(zh ? 'zh-CN' : 'en-US') }}</small><p>{{ entry.filename || t('表达构想 · 未关联DNA', 'Expression concept · no DNA linked') }}</p><span>{{ roleName(entry.sequence_link?.role) }}</span><p v-if="entry.sequence_link?.note">{{ entry.sequence_link.note }}</p></div><button class="text-button" :disabled="saving || entry.version === construct.version" @click="emit('version', entry.version)">{{ t('查看版本', 'View version') }} {{ entry.version }}<ArrowUpRight :size="13" /></button></article></section>
  </section>
</template>
