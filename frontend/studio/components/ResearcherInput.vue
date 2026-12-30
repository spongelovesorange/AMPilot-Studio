<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import { computed, nextTick, onMounted, ref, watch } from 'vue';
import { Plus, Pencil, History, RotateCcw, Save, ArrowUpRight } from './icons';
import '../styles/researcher-input.css';
import ResearchDecisions from './ResearchDecisions.vue';

type Row = Record<string, any>;
const props = defineProps<{ threadId: string; notes: Row[]; decisions: Row[]; items: Row[]; busy: boolean; seed?: Row | null; focusRequest?: { id: string; token: number } | null; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ updated: []; discuss: [text: string]; undo: [id: string]; open: [id: string]; decision: [decision?: Row]; source: [id: string]; seeded: []; located: [] }>();
const inputRoot = ref<HTMLElement>(), locatedId = ref('');
async function locate(request?: { id: string; token: number } | null) {
  if (!request) return;
  await nextTick();
  const note = Array.from(inputRoot.value?.querySelectorAll<HTMLElement>('[data-note-id]') || []).find(el => el.dataset.noteId === request.id);
  const target = note || inputRoot.value;
  if (!target?.getClientRects().length) return;
  locatedId.value = note ? request.id : '';
  target.scrollIntoView({ block: 'start', behavior: 'instant' }); target.focus({ preventScroll: true });
  emit('located');
}
watch(() => props.focusRequest, locate);
const labels = computed<Record<string, string>>(() => props.zh ? { experience: '实验室经验', constraint: '实际限制条件', preference: '偏好', question: '待解决问题' } : { experience: 'Lab experience', constraint: 'Practical constraint', preference: 'Preference', question: 'Open question' });
const active = computed(() => props.notes.filter(n => n.status === 'active'));
const archived = computed(() => props.notes.filter(n => n.status === 'archived'));
const empty = () => ({ id: '', version: 0, title: '', kind: 'experience', text: '', basis: '', related_item_id: '', status: 'active' });
const draft = ref(empty()), editing = ref(false), saving = ref(false), error = ref(''), feedback = ref('');
const titleInput = ref<HTMLInputElement>(), historyId = ref(''), historyRows = ref<Row[]>([]), historyLoading = ref(false), conflict = ref(false);
const storageKey = `ampilot.researcher-input.${props.threadId}`;
const linkedItems = computed(() => props.items.filter(i => !['figure', 'plan'].includes(i.kind)));
const currentSaved = computed(() => props.notes.find(n => n.id === draft.value.id));
const pendingSeed = ref<Row | null>(null);
const seedNotice = ref<HTMLElement>();
function receiveSeed(seed?: Row | null) {
  if (!seed) return;
  emit('seeded');
  if (editing.value) {
    pendingSeed.value = seed;
    nextTick(() => { seedNotice.value?.scrollIntoView({ block: 'center', behavior: 'instant' }); seedNotice.value?.focus({ preventScroll: true }); });
    return;
  }
  useSeed(seed);
}
async function keepCurrentDraft() { pendingSeed.value = null; await nextTick(); titleInput.value?.focus(); }
async function useSeed(seed: Row) {
  pendingSeed.value = null;
  draft.value = { ...empty(), ...seed };
  editing.value = true; error.value = ''; conflict.value = false;
  feedback.value = t('请查看这个起点，并在保存前补充你自己的输入。', 'Review this starting point and add your own input before saving.');
  keepDraft(); await nextTick(); titleInput.value?.focus();
}
watch(() => props.seed, receiveSeed);
const relatedTitle = (id: string) => props.items.find(i => i.id === id)?.title || t('相关研究', 'Related research');

function keepDraft() {
  try {
    if (editing.value) localStorage.setItem(storageKey, JSON.stringify(draft.value));
    else localStorage.removeItem(storageKey);
  } catch { /* The editor still works when browser storage is unavailable. */ }
}
watch(draft, keepDraft, { deep: true });
onMounted(() => {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || 'null');
    if (saved && typeof saved.text === 'string' && typeof saved.title === 'string') { draft.value = { ...empty(), ...saved }; editing.value = true; feedback.value = t('你未完成的备注已恢复。', 'Your unfinished note was restored.'); }
  } catch { /* Ignore invalid local drafts. */ }
  receiveSeed(props.seed);
  if (!props.seed) locate(props.focusRequest);
});
async function edit(note?: Row) {
  draft.value = note ? { id: note.id, version: note.version, title: note.title, kind: note.kind, text: note.text, basis: note.basis, related_item_id: note.related_item_id || '', status: note.status } : empty();
  editing.value = true; error.value = ''; feedback.value = ''; conflict.value = false; keepDraft();
  await nextTick(); titleInput.value?.focus();
}
function closeEditor() { editing.value = false; keepDraft(); error.value = ''; conflict.value = false; }
async function request(path: string, body?: Row) {
  const response = await fetch(`/api/studio/threads/${props.threadId}/researcher-notes${path}`, body ? {
    method: body.id ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' },
    body: JSON.stringify({ title: body.title, kind: body.kind, text: body.text, basis: body.basis, related_item_id: body.related_item_id || null, status: body.status, version: body.version || null }),
  } : undefined);
  const data = await response.json();
  if (!response.ok) { conflict.value = response.status === 409; throw new Error(typeof data.detail === 'string' ? data.detail : t('备注未能保存。你的草稿仍然保留在这里。', 'The note could not be saved. Your draft is still here.')); }
  return data;
}
async function save(note: Row = draft.value) {
  if (saving.value) return;
  saving.value = true; error.value = ''; feedback.value = ''; conflict.value = false;
  try {
    await request(note.id ? '/' + note.id : '', note);
    if (note === draft.value) closeEditor();
    historyId.value = '';
    feedback.value = note.status === 'archived' ? t('已归档。这条备注不再指导研究方向。', 'Archived. This note no longer guides the research.') : t('已保存，将用于后续的回复与整理报告。已有文档需要复核。', 'Saved for future responses and assembled reports. Existing documents need review.');
    emit('updated');
  } catch (e: any) { error.value = e.message; emit('updated'); }
  finally { saving.value = false; }
}
async function showHistory(note: Row) {
  if (historyId.value === note.id) { historyId.value = ''; return; }
  historyId.value = note.id; historyRows.value = []; historyLoading.value = true; error.value = '';
  try { const rows = await request('/' + note.id + '/versions'); if (historyId.value === note.id) historyRows.value = rows; }
  catch (e: any) { error.value = e.message; }
  finally { historyLoading.value = false; }
}
function restoreVersion(note: Row) {
  const current = props.notes.find(n => n.id === note.id);
  if (current) edit({ ...note, version: current.version, status: 'active' });
}
function discuss(note?: Row) {
  emit('discuss', note
    ? t(`请考虑我的备注「${note.title}」（版本 ${note.version}）。它如何影响我们的设计？它与现有证据在哪些地方一致或冲突？什么能帮助解决其中的不确定性？请保持比较简明，在采纳变更前先和我讨论。`, `Consider my note "${note.title}" (version ${note.version}). How does it affect our design, where does it agree or conflict with the evidence, and what would help resolve uncertainty? Keep the comparison concise and discuss changes with me before adopting them.`)
    : t('请和我一起审查我们当前的设计。请使用我现有的研究者备注与已采纳的决策。说明最有力的证据、尚未解决的假设、重要的权衡，以及哪些新证据会改变你的判断。请帮我决定下一个有用的步骤；现在还不要选定路线或生成更多候选。', 'Review our current design together. Use my current researcher notes and adopted decisions. Explain the strongest evidence, unresolved assumptions, important tradeoffs, and which new evidence would change your judgment. Help me decide the next useful step; do not choose a route or generate more candidates yet.'));
}
</script>

<template>
  <section ref="inputRoot" class="researcher-input" :aria-label="t('你的研究输入', 'Your research input')" tabindex="-1">
    <div class="input-heading"><div class="space-input-title"><div><span class="eyebrow">{{ t('由你撰写', 'Written by you') }}</span><h2>{{ t('你的实验室条件', 'Your lab context') }}</h2></div></div><button v-if="!editing" class="quiet" @click="edit()"><Plus :size="16" />{{ t('添加备注', 'Add a note') }}</button></div>
    <p class="input-intro">{{ t('把你的经验、限制条件和问题保留在设计中。随着你了解更多，可以随时修改它们。', 'Keep your experience, constraints and questions in the design. You can change them as you learn.') }}</p>
    <p v-if="feedback" class="input-feedback" role="status">{{ feedback }}</p>
    <p v-if="error" class="input-error" role="alert">{{ error }}</p>
    <div v-if="pendingSeed" ref="seedNotice" class="input-seed-notice" role="status" tabindex="-1"><p>{{ t('你有一条未完成的备注。可以保留它，或用选中的起点替换这份草稿。', 'You have an unfinished note. Keep it, or replace this draft with the selected starting point.') }}</p><button class="text-button" @click="keepCurrentDraft">{{ t('保留我的草稿', 'Keep my draft') }}</button><button class="text-button" :disabled="saving" @click="useSeed(pendingSeed!)">{{ t('使用选中的起点', 'Use selected starting point') }}</button></div>
    <form v-if="editing" class="researcher-note-form" @submit.prevent="save()">
      <label>{{ t('这是哪种输入？', 'What kind of input?') }}<select v-model="draft.kind"><option v-for="(label, value) in labels" :key="value" :value="value">{{ label }}</option></select></label>
      <label>{{ t('标题', 'Title') }}<input ref="titleInput" v-model="draft.title" required maxlength="120" :placeholder="t('例如：我们实验室有效的做法', 'e.g. What worked in our lab')"></label>
      <label>{{ t('你的备注', 'Your note') }}<textarea v-model="draft.text" required maxlength="3000" rows="5" :placeholder="t('你观察到了什么？什么对你来说重要？或者我们应该质疑什么？', 'What have you observed, what matters to you, or what should we question?')"></textarea></label>
      <label>{{ t('条件或理由', 'Conditions or reasoning') }} <span class="subtle">{{ t('可选', 'Optional') }}</span><textarea v-model="draft.basis" maxlength="1000" rows="3" :placeholder="t('这是什么时候观察到的？在什么条件下？为什么重要？', 'When was this observed? Under which conditions? Why does it matter?')"></textarea></label>
      <label v-if="linkedItems.length">{{ t('相关研究', 'Related research') }} <span class="subtle">{{ t('可选', 'Optional') }}</span><select v-model="draft.related_item_id"><option value="">{{ t('整个研究', 'Whole research') }}</option><option v-for="item in linkedItems" :key="item.id" :value="item.id">{{ item.title }}</option></select></label>
      <p v-if="busy" class="input-save-context">{{ t('保存会暂停当前的回复，这样AMPilot就不会基于过时的信息继续。准备好后可以继续对话。', 'Saving pauses the current response so AMPilot cannot continue with outdated context. Continue the conversation when you are ready.') }}</p>
      <p v-else class="subtle">{{ t('已保存的备注会影响后续的回复。一条备注并不代表已采纳某个候选清单、路线或实验方案。', 'Saved notes inform future responses. A note does not adopt a shortlist, route or experiment.') }}</p>
      <div class="input-actions"><button type="submit" class="primary" :disabled="saving || !draft.title.trim() || !draft.text.trim()"><Save :size="15" />{{ saving ? t('正在保存…', 'Saving…') : t('保存我的输入', 'Save my input') }}</button><button type="button" class="text-button" :disabled="saving" @click="closeEditor">{{ t('丢弃草稿', 'Discard draft') }}</button></div>
      <p v-if="conflict && currentSaved" class="input-conflict">{{ t('在加载最新版本前，请先复制你想保留的文本。', 'Copy any text you want to keep before loading the latest version.') }}<button type="button" class="text-button" @click="edit(currentSaved)">{{ t('加载最新已保存的备注', 'Load latest saved note') }}</button></p>
    </form>
    <p v-if="!active.length && !editing" class="input-empty">{{ t('从只有你才知道的信息开始：可用的设备、以往的结果、预算限制，或者对设计的担忧。', 'Start with something only you know: available equipment, a previous result, a budget constraint or a concern about the design.') }}</p>
    <article v-for="note in active" :key="note.id" class="researcher-note" :class="{ 'researcher-note--located': locatedId === note.id }" :data-note-id="note.id" :aria-label="note.title" tabindex="-1">
      <div class="input-note-meta"><span>{{ labels[note.kind] }}</span><small>{{ t('你', 'You') }} · v{{ note.version }}</small></div><h3>{{ note.title }}</h3><p class="input-note-text">{{ note.text }}</p>
      <details v-if="note.basis"><summary>{{ t('条件与理由', 'Conditions & reasoning') }}</summary><p class="input-note-text">{{ note.basis }}</p></details>
      <button v-if="note.related_item_id" class="text-button input-related" @click="emit('open', note.related_item_id)">{{ relatedTitle(note.related_item_id) }}<ArrowUpRight :size="13" /></button>
      <div class="input-note-actions"><button class="text-button" @click="discuss(note)">{{ t('讨论影响', 'Discuss impact') }}</button><button class="text-button" :disabled="saving || editing" @click="edit(note)"><Pencil :size="13" />{{ t('编辑', 'Edit') }}</button><button class="text-button" :disabled="saving" @click="showHistory(note)"><History :size="13" />{{ t('历史', 'History') }}</button><button class="text-button" :disabled="saving || editing" @click="save({ ...note, status: 'archived' })">{{ t('归档', 'Archive') }}</button></div>
    </article>
    <details v-if="archived.length" class="input-archived"><summary>{{ t('已归档的备注', 'Archived notes') }} · {{ archived.length }}</summary><p class="subtle">{{ t('保留用于追溯来源。这些备注不再指导设计。', 'Kept for provenance. These no longer guide the design.') }}</p><div v-for="note in archived" :key="note.id"><strong>{{ note.title }}</strong><small>{{ t('版本', 'Version') }} {{ note.version }}</small><div class="input-note-actions"><button class="text-button" :disabled="saving" @click="showHistory(note)">{{ t('历史', 'History') }}</button><button class="text-button" :disabled="saving || editing" @click="edit({ ...note, status: 'active' })">{{ t('查看并恢复', 'Review & restore') }}</button></div></div></details>
    <section v-if="historyId" class="input-history" :aria-label="t('研究者备注历史', 'Researcher note history')"><h3>{{ t('备注历史', 'Note history') }}</h3><p v-if="historyLoading" role="status">{{ t('正在打开已保存的版本…', 'Opening saved versions…') }}</p><details v-for="note in historyRows" :key="note.version"><summary>{{ t('版本', 'Version') }} {{ note.version }} · {{ note.status }} · {{ new Date(note.updated).toLocaleDateString(zh ? 'zh-CN' : 'en-US') }}</summary><h4>{{ note.title }}</h4><p class="input-note-text">{{ note.text }}</p><p v-if="note.basis" class="input-note-text subtle">{{ note.basis }}</p><button class="text-button" :disabled="saving || editing" @click="restoreVersion(note)">{{ t('把这个版本作为草稿使用', 'Use this version as a draft') }}</button></details></section>
    <ResearchDecisions :decisions="decisions" :items="items" :zh="zh" @edit="emit('decision', $event)" @undo="emit('undo', $event)" @discuss="emit('discuss', $event)" @open="emit('open', $event)" @source="emit('source', $event)" />
    <button class="quiet full-width input-review" @click="discuss()">{{ t('一起审查这个设计', 'Review the design together') }}<ArrowUpRight :size="15" /></button>
  </section>
</template>
