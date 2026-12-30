<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { ArrowUpRight, ChevronDown, Check, History, RotateCcw } from './icons';
import '../styles/document-review.css';
type Row = Record<string, any>;
const props = defineProps<{ threadId: string; document: Row; dirty: boolean; version: number; expanded: boolean; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ updated: []; opened: [value: boolean]; discuss: [text: string]; source: [id: string]; research: [id: string]; file: [id: string] }>();
const addingNote = ref(false);
const opened = computed(() => props.expanded);
const loading = ref(false), saving = ref(false), error = ref(''), feedback = ref('');
const data = ref<Row | null>(null), note = ref(''), acknowledged = ref(false), pending = ref<Row | null>(null), conflict = ref(false);
const controller = new AbortController();
const key = `ampilot.document-review.${props.threadId}.${props.document.id}`;
const summary = computed(() => props.document.review || {});
const changed = computed(() => !!data.value && (conflict.value || data.value.context_token !== summary.value.context_token || data.value.document_version !== props.document.version));
const unsaved = computed(() => props.dirty || props.version !== props.document.version);
const showForm = computed(() => data.value?.status !== 'reviewed' || !!note.value || !!pending.value || addingNote.value);
const valid = computed(() => !!data.value && !changed.value && !unsaved.value && acknowledged.value && !!note.value.trim());
const groupLabel = (kind: string) => ((props.zh ? { project: '项目背景', file: '研究文件', note: '研究者输入', decision: '研究者选择', analysis: '已保存的分析', source: '引用来源', observations: '导入的观测数据', direction: '研究方向', figure: '引用的图示' } : { project: 'Project context', file: 'Research file', note: 'Researcher input', decision: 'Researcher choice', analysis: 'Saved analysis', source: 'Cited source', observations: 'Imported observations', direction: 'Research direction', figure: 'Cited figure' }) as Row)[kind] || t('研究背景', 'Research context');
const changeLabel = (change: Row) => change.change === 'removed' ? ((props.zh ? { note: '已归档', decision: '已撤回', source: '不再被引用' } : { note: 'Archived', decision: 'Withdrawn', source: 'No longer cited' }) as Row)[change.kind] || t('已移除', 'Removed') : change.change === 'added' ? t('已新增', 'Added') : t('已更新', 'Updated');
function persist() {
  try { if (note.value || pending.value) localStorage.setItem(key, JSON.stringify({ note: note.value, pending: pending.value })); else localStorage.removeItem(key); }
  catch { /* The review remains usable without browser storage. */ }
}
watch([note, pending], persist, { deep: true });
watch(changed, value => { if (value) acknowledged.value = false; });
async function request(body?: Row) {
  const operation = new AbortController(), abort = () => operation.abort();
  controller.signal.addEventListener('abort', abort, { once: true });
  if (controller.signal.aborted) abort();
  const timer = setTimeout(abort, 30000);
  try {
    const response = await fetch(`/api/studio/threads/${props.threadId}/documents/${props.document.id}/review`, {
      signal: operation.signal, ...(body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: JSON.stringify(body) } : {}),
    });
    const result = await response.json();
    if (!response.ok) throw Object.assign(new Error(typeof result.detail === 'string' ? result.detail : t('无法加载该审查。', 'The review could not be loaded.')), { status: response.status });
    return result;
  } finally { clearTimeout(timer); controller.signal.removeEventListener('abort', abort); }
}
async function load() {
  if (loading.value || saving.value) return;
  loading.value = true; error.value = ''; acknowledged.value = false;
  try { data.value = await request(); conflict.value = false; emit('updated'); }
  catch (e: any) { if (!controller.signal.aborted) error.value = e.name === 'AbortError' ? t('比较加载耗时过长。你的备注已保留；请重试。', 'The comparison took too long to load. Your note is preserved; try again.') : e.message; }
  finally { loading.value = false; }
}
function toggle() { const next = !opened.value; emit('opened', next); if (next) load(); }
onMounted(() => {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || 'null');
    if (typeof saved?.note === 'string') { note.value = saved.note; pending.value = saved.pending || null; feedback.value = t('你未完成的审查备注已恢复。', 'Your unfinished review note was restored.'); }
  } catch { /* Ignore an invalid local draft. */ }
});
onBeforeUnmount(() => { persist(); controller.abort(); emit('opened', false); });
async function save() {
  if (saving.value || (!pending.value && !valid.value)) return;
  saving.value = true; error.value = ''; feedback.value = '';
  if (!pending.value) pending.value = { version: data.value!.document_version, context_token: data.value!.context_token, note: note.value.trim(), client_id: crypto.randomUUID() };
  persist();
  try {
    const result = await request(pending.value!);
    pending.value = null; note.value = ''; acknowledged.value = false; addingNote.value = false; persist();
    feedback.value = t(`你对版本 ${result.document_version} 的审查已记录。你未解决的关切会一直保留在这份文档中。`, `Your review of version ${result.document_version} was recorded. Your open concerns stay with the document.`);
    data.value = await request(); emit('updated');
  } catch (e: any) {
    if (e.name === 'AbortError' && controller.signal.aborted) return;
    if (e.status && e.status < 500) { pending.value = null; conflict.value = e.status === 409; acknowledged.value = false; }
    error.value = pending.value ? t('保存结果不确定。请检查保存状态，以便安全地重试同一请求。', 'The save result is uncertain. Check save status to retry the same request safely.') : e.message;
  } finally { saving.value = false; }
}
function discuss() {
  const text = t(`请对照我们当前的研究，审查「${props.document.title}」（文档 ${props.document.id}）。请先阅读已保存的文档及其审查变更。请说明哪些新的研究者输入、分析、引用证据或观测数据对它有影响，哪些可以保持不变，哪些仍需要我做判断。请保留我的编辑与历史图示；在重写或采纳新的选择前先和我讨论其影响。`, `Please review “${props.document.title}” (document ${props.document.id}) against our current research. Read the saved document and its review changes first. Explain which new researcher input, analysis, cited evidence or observations affect it, what can stay, and what still needs my judgment. Preserve my edits and historical figures; discuss the impact before rewriting or adopting new choices.`);
  emit('discuss', text + (note.value.trim() ? t(`\n\n我用于讨论的审查备注：\n${note.value.trim()}`, `\n\nMy review notes for discussion:\n${note.value.trim()}`) : ''));
}
</script>

<template>
  <section class="document-review" :class="{ expanded: opened }" :aria-label="t('文档审查', 'Document review')">
    <button class="document-review-toggle" :aria-expanded="opened" @click="toggle">
      <span><span class="document-review-kicker">{{ t('研究者审查', 'Researcher review') }}</span><strong>{{ summary.label || t('审查这份草稿', 'Review this draft') }}<span v-if="summary.change_count" class="review-count">{{ summary.change_count }}</span></strong></span>
      <span class="document-review-toggle-action">{{ opened ? t('返回草稿', 'Back to draft') : t('打开审查', 'Open review') }}<ChevronDown :size="15" :class="{ flipped: opened }" /></span>
    </button>
    <div v-if="opened" class="document-review-body">
      <p v-if="loading" role="status" class="subtle">{{ t('正在比较已保存的研究背景…', 'Comparing saved research context…') }}</p>
      <p v-if="feedback" class="input-feedback" role="status">{{ feedback }}</p>
      <p v-if="error" class="input-error" role="alert">{{ error }}</p>
      <template v-if="data">
        <div v-if="changed" class="document-review-changed" role="status"><strong>{{ t('文档或研究内容已发生变化。', 'The document or research has changed.') }}</strong><p>{{ t('你的备注已保留。请重新加载比较结果，在记录之前先查看这些变化。', 'Your note is preserved. Reload the comparison and review the changes before recording it.') }}</p><button class="quiet" :disabled="loading || saving || !!pending" @click="load"><RotateCcw :size="14" />{{ t('重新加载比较', 'Reload comparison') }}</button></div>
        <div class="document-review-intro"><h3>{{ data.baseline_known ? t('有什么变化？', 'What changed?') : t('从现有的背景信息开始', 'Start from the available context') }}</h3><p v-if="data.baseline_known">{{ t('对比对象：', 'Compared with') }} {{ data.last_review ? t('你审查过的', 'your review of') : t('输入快照对应的', 'the input snapshot for') }} {{ t('版本', 'version') }} {{ data.baseline_version }}<template v-if="data.last_review"> · {{ new Date(data.last_review.created).toLocaleString(zh ? 'zh-CN' : 'en-US') }}</template>{{ t('。', '. ') }}{{ t('请判断哪些变化对这份草稿重要。', 'Decide which changes matter to this draft.') }}</p><p v-else>{{ t('这份更早的草稿没有已保存的输入快照。请查看下方当前的背景信息；其原始依据已无法还原。', 'This earlier draft has no saved input snapshot. Review the current context below; its original basis cannot be reconstructed.') }}</p></div>
        <p v-if="data.baseline_known && !data.changes.length" class="document-review-empty">{{ data.status === 'document_changed' ? t('已保存的文档有更新的版本。没有被追踪的研究输入发生变化。', 'The saved document has a newer version. No tracked research inputs changed.') : t('没有被追踪的研究输入发生变化。', 'No tracked research inputs changed.') }} {{ t('这并不核实其论断的准确性。', 'This does not check the accuracy of its claims.') }}</p>
        <div class="document-review-changes">
          <details v-for="change in data.changes" :key="change.kind + change.id" class="review-change">
            <summary><span><small>{{ groupLabel(change.kind) }} · {{ changeLabel(change) }}</small><strong>{{ change.title }}</strong></span><ChevronDown :size="14" /></summary>
            <div class="review-comparison"><div v-if="change.before"><span class="review-side-label">{{ t('先前', 'Previous') }}<template v-if="change.before.version"> · v{{ change.before.version }}</template></span><p>{{ change.before.detail }}</p><p v-if="change.before.basis && change.before.basis !== change.before.detail" class="review-basis">{{ t('背景：', 'Context: ') }}{{ change.before.basis }}</p><small v-if="change.before.coverage">{{ change.before.coverage }}</small></div><div v-if="change.after"><span class="review-side-label">{{ t('当前', 'Current') }}<template v-if="change.after.version"> · v{{ change.after.version }}</template></span><p>{{ change.after.detail }}</p><p v-if="change.after.basis && change.after.basis !== change.after.detail" class="review-basis">{{ t('背景：', 'Context: ') }}{{ change.after.basis }}</p><small v-if="change.after.coverage">{{ change.after.coverage }}</small></div></div>
            <button v-if="change.kind === 'file' && change.after" class="text-button" @click="emit('file', change.id)">{{ t('打开研究文件', 'Open research file') }}<ArrowUpRight :size="13" /></button><button v-if="change.kind === 'analysis' && change.after" class="text-button" @click="emit('research', change.id)">{{ t('打开已保存的分析', 'Open saved analysis') }}<ArrowUpRight :size="13" /></button><button v-if="change.kind === 'source' && change.after?.coverage !== 'unavailable'" class="text-button" @click="emit('source', change.id)">{{ t('阅读引用来源', 'Read cited source') }}<ArrowUpRight :size="13" /></button>
          </details>
        </div>
        <details class="review-current-context" :open="!data.baseline_known"><summary>{{ t('当前研究背景', 'Current research context') }} · {{ data.current_context.records.length }} {{ t('条记录', 'records') }}</summary><p class="subtle">{{ data.current_context.scope }}</p><details v-for="record in data.current_context.records" :key="record.kind + record.id" class="review-change"><summary><span><small>{{ groupLabel(record.kind) }}</small><strong>{{ record.title }}</strong></span><ChevronDown :size="14" /></summary><p>{{ record.detail }}</p><p v-if="record.basis && record.basis !== record.detail" class="review-basis">{{ t('背景：', 'Context: ') }}{{ record.basis }}</p><small v-if="record.coverage">{{ record.coverage }}</small><button v-if="record.kind === 'file'" class="text-button" @click="emit('file', record.id)">{{ t('打开研究文件', 'Open research file') }}</button><button v-if="record.kind === 'analysis'" class="text-button" @click="emit('research', record.id)">{{ t('打开已保存的分析', 'Open saved analysis') }}</button><button v-if="record.kind === 'source' && record.coverage !== 'unavailable'" class="text-button" @click="emit('source', record.id)">{{ t('阅读引用来源', 'Read cited source') }}</button></details></details>
        <button class="quiet review-discuss" @click="discuss">{{ t('和AMPilot讨论这些变化', 'Discuss these changes with AMPilot') }}<ArrowUpRight :size="15" /></button>
        <section v-if="data.status === 'reviewed' && !showForm" class="document-review-latest"><h3>{{ t('你已记录的审查', 'Your recorded review') }}</h3><p>{{ data.last_review.note }}</p><small>{{ t('版本', 'Version') }} {{ data.last_review.document_version }} · {{ new Date(data.last_review.created).toLocaleString(zh ? 'zh-CN' : 'en-US') }}</small><p class="subtle">{{ data.scope }}</p><button class="text-button" @click="addingNote = true">{{ t('添加另一条审查备注', 'Add another review note') }}</button></section>
        <form v-if="showForm" class="document-review-form" @submit.prevent="save">
          <h3>{{ t('你的审查备注', 'Your review note') }}</h3><p>{{ t(`记录你检查了什么、还有哪些未解决的问题。这会保存你对版本 ${data.document_version} 的审查；它不会改变文档内容，也不代表采纳某个设计选择。`, `Record what you checked and what remains unresolved. This saves your review of version ${data.document_version}; it does not change the document or adopt a design choice.`) }}</p>
          <label for="document-review-note">{{ t('这份草稿应该带上什么信息？', 'What should travel with this draft?') }}</label><textarea id="document-review-note" v-model="note" maxlength="2000" :disabled="saving || !!pending" rows="4" :placeholder="t('我检查了…… 我们仍需要…… 如果出现……我会重新考虑', 'I checked… We still need… I would revisit this if…')" />
          <label class="review-acknowledgment"><input v-model="acknowledged" type="checkbox" :disabled="saving || !!pending || changed || unsaved">{{ t('我已审查这份已保存的版本及此处显示的研究背景。', 'I reviewed this saved version and the research context shown here.') }}</label>
          <p v-if="unsaved" class="review-save-hint">{{ t('请先保存或加载最新文档，再记录审查。你的备注会保留在这里。', 'Save or load the latest document before recording a review. Your note stays here.') }}</p>
          <div class="review-record-actions"><button class="primary" :disabled="saving || (!pending && !valid)" type="submit"><Check :size="15" />{{ saving ? t('正在记录…', 'Recording…') : pending ? t('检查保存状态', 'Check save status') : t('记录审查', 'Record review') }}</button><small>{{ data.scope }}</small></div>
        </form>
        <details v-if="data.history.length" class="document-review-history"><summary><History :size="14" />{{ t('审查历史', 'Review history') }} · {{ data.history.length }}</summary><article v-for="entry in data.history" :key="entry.id"><strong>{{ t('版本', 'Version') }} {{ entry.document_version }} · {{ new Date(entry.created).toLocaleString(zh ? 'zh-CN' : 'en-US') }}</strong><p>{{ entry.note }}</p></article></details>
      </template>
      <button v-if="!data && error" class="quiet" :disabled="loading" @click="load">{{ t('重试', 'Try again') }}</button>
    </div>
  </section>
</template>
