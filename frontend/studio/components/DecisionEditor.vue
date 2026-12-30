<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { X, Save, Check } from './icons';
import '../styles/research-decisions.css';

type Row = Record<string, any>;
const props = defineProps<{ threadId: string; revision: number; decision?: Row; message?: Row; seed?: Row; busy: boolean; zh?: boolean }>();
// The researcher records their own scientific decisions here, and every word of it was
// English inside an otherwise Chinese interface -- including the four field labels that say
// what to write. Same helper the sibling panels use.
const t = (cn: string, en: string) => (props.zh ? cn : en);
const emit = defineEmits<{ close: []; saved: [row: Row]; updated: [] }>();
const dialog = ref<HTMLDialogElement>(), titleInput = ref<HTMLInputElement>();
const draftKey = `ampilot.decision-draft.${props.threadId}.${props.decision?.id || props.message?.id || 'new'}`;
const original = String(props.message?.text || '');
const draft = ref({ title: props.decision?.title || props.seed?.title || '',
  answer: props.decision?.payload.answer || props.seed?.answer || (original.length <= 3000 ? original : ''),
  rationale: props.decision?.payload.rationale || props.seed?.rationale || '',
  would_change_mind: props.decision?.payload.would_change_mind || props.seed?.would_change_mind || '',
  source_message_id: props.message?.id || null, supersedes_id: props.decision?.id || null,
  base_revision: props.revision, client_id: crypto.randomUUID() });
const pending = ref<Row | null>(null), saving = ref(false), error = ref(''), feedback = ref(''), conflict = ref<Row | null>(null);
const saved = ref<Row | null>(null);
const sourceMatches = computed(() => !draft.value.source_message_id || (draft.value.answer.trim() && original.replace(/\s+/g, ' ').includes(draft.value.answer.trim().replace(/\s+/g, ' '))));
const valid = computed(() => draft.value.title.trim() && draft.value.answer.trim() && draft.value.answer.length <= 3000 && sourceMatches.value);
const currentChoices = computed(() => (conflict.value?.decisions || []).filter((d: Row) => !d.revoked));
const currentNotes = computed(() => (conflict.value?.researcher_notes || []).filter((n: Row) => n.status === 'active'));
const latestDirection = computed(() => conflict.value?.messages?.filter((m: Row) => m.role === 'user').at(-1));
const replacedElsewhere = computed(() => conflict.value && draft.value.supersedes_id && !currentChoices.value.some((d: Row) => d.id === draft.value.supersedes_id));
let controller: AbortController | undefined;
function persist() {
  try { localStorage.setItem(draftKey, JSON.stringify({ draft: draft.value, pending: pending.value })); } catch { /* Editing remains available without browser storage. */ }
}
watch([draft, pending], persist, { deep: true });
onMounted(async () => {
  try {
    const local = JSON.parse(localStorage.getItem(draftKey) || 'null');
    if (local?.draft && typeof local.draft.answer === 'string' && typeof local.draft.title === 'string') {
      draft.value = local.draft; pending.value = local.pending || null;
      feedback.value = pending.value ? 'A previous save needs checking. Retry safely to retrieve its result.' : 'Your unfinished decision was restored.';
    }
  } catch { /* Ignore invalid drafts. */ }
  dialog.value?.showModal(); await nextTick(); titleInput.value?.focus();
});
onBeforeUnmount(() => { controller?.abort(); dialog.value?.close(); });
function close(discard = false) {
  if (saving.value) return;
  if (discard || saved.value) { try { localStorage.removeItem(draftKey); } catch { /* Optional storage. */ } }
  else persist();
  emit('close');
}
function useCurrentContext() {
  if (!conflict.value || replacedElsewhere.value) return;
  draft.value.base_revision = conflict.value.thread.revision;
  draft.value.client_id = crypto.randomUUID(); conflict.value = null; error.value = '';
  feedback.value = 'Your draft is unchanged. Review it alongside the current choices, then save.';
}
async function save() {
  if (saving.value || (!pending.value && !valid.value)) return;
  saving.value = true; error.value = ''; feedback.value = '';
  // Persist the exact request before dispatch. A lost response can be retried
  // after reload without adopting twice or substituting a different draft.
  if (!pending.value) pending.value = { ...draft.value };
  persist(); controller = new AbortController(); const timer = setTimeout(() => controller?.abort(), 30000);
  try {
    const response = await fetch(`/api/studio/threads/${props.threadId}/decisions`, { method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: JSON.stringify(pending.value), signal: controller.signal });
    const data = await response.json();
    if (!response.ok) {
      if (response.status < 500) { pending.value = null; draft.value.client_id = crypto.randomUUID(); }
      if (response.status === 409) {
        const latest = await fetch(`/api/studio/threads/${props.threadId}`, { signal: controller.signal });
        if (latest.ok) conflict.value = await latest.json();
        emit('updated');
      }
      throw new Error(typeof data.detail === 'string' ? data.detail : 'The decision could not be saved. Your draft is preserved.');
    }
    saved.value = data; pending.value = null;
    await nextTick(); try { localStorage.removeItem(draftKey); } catch { /* Optional storage. */ }
    emit('saved', data);
  } catch (e: any) {
    error.value = pending.value ? 'The save result is uncertain. Check save status to retry the same request safely; your words are preserved.' : e.message;
  } finally { clearTimeout(timer); saving.value = false; }
}
</script>

<template>
  <Teleport to="body"><dialog ref="dialog" class="decision-dialog" aria-labelledby="decision-editor-title" @cancel.prevent="close()">
    <header><div><span class="eyebrow">{{ t('你的研究 · 你的决定', 'Your research · Your choice') }}</span><h2 id="decision-editor-title">{{ saved ? t('决策已记录', 'Decision recorded') : decision ? t('修改你的决策', 'Revise your decision') : t('记录你的决策', 'Record your decision') }}</h2></div><button class="icon-button" :disabled="saving" :aria-label="t('关闭决策编辑器', 'Close decision editor')" @click="close()"><X :size="19" /></button></header>
    <section v-if="saved" class="decision-saved" role="status"><Check :size="28" /><h3>{{ saved.title }}</h3><p>{{ saved.revoked ? t('这条记录已经被修改或撤回了，当前生效的决定在“你的输入”里。', 'This save was already recorded and has since been revised or withdrawn. The current choices are in Your input.') : t('你的决定已保存，AMPilot 之后的回复会按它来；已有报告会被标记为需要复核。', 'Your choice is saved. AMPilot will use it in future responses. Existing reports are marked for review.') }}</p><p v-if="saved.payload.supersedes_id">{{ t('上一个决定保留在决策历史里。', 'The previous choice remains in decision history.') }}</p><button class="primary" @click="close()">{{ t('完成', 'Done') }}</button></section>
    <form v-else @submit.prevent="save">
      <p class="decision-intro">{{ t('把你已经做出的决定连同理由一起存下来，AMPilot 会记住。你随时可以回来改。', 'Save a choice you have made, with the reasoning you want AMPilot to keep. You can revisit it at any time.') }}</p>
      <p v-if="feedback" class="input-feedback" role="status">{{ feedback }}</p>
      <p v-if="error" class="input-error" role="alert">{{ error }}</p>
      <fieldset :disabled="saving || !!pending" class="researcher-note-form">
        <label>{{ t('决策标题', 'Decision title') }}<input ref="titleInput" v-model="draft.title" required maxlength="140" :placeholder="t('例如：首轮中试的生产路线', 'e.g. Production route for the first pilot')"></label>
        <label>{{ t('我的决定', 'My decision') }}<textarea v-model="draft.answer" :aria-label="t('我的决定', 'My decision')" aria-describedby="decision-count" required maxlength="3000" rows="4" :placeholder="t('写下你选了什么，包括附带的条件。', 'State what you have chosen, including any conditions.')"></textarea><span id="decision-count" class="decision-counter">{{ draft.answer.length.toLocaleString() }} / 3,000</span></label>
        <div v-if="draft.source_message_id" class="decision-source"><span>{{ t('已关联到你原来那条消息', 'Linked to your original message') }}</span><p v-if="!sourceMatches">{{ t('请用你消息里的原句，或者另写一句。', 'Use an exact excerpt of your message, or write a new statement.') }}</p><details><summary>{{ t('查看原话', 'Read original words') }}</summary><p class="input-note-text">{{ original }}</p></details><button type="button" class="text-button" @click="draft.source_message_id = null">{{ t('改成另写一句', 'Write a new statement instead') }}</button></div>
        <label>{{ t('我为什么这么选', 'Why I chose this') }} <span class="subtle">{{ t('可不填', 'Optional') }}</span><textarea v-model="draft.rationale" maxlength="1500" rows="3" :placeholder="t('你的经验、证据，或者现实里的权衡。', 'Your experience, evidence or practical tradeoff.')"></textarea></label>
        <label>{{ t('什么会让我改主意', 'What would change my mind?') }} <span class="subtle">{{ t('可不填', 'Optional') }}</span><textarea v-model="draft.would_change_mind" maxlength="1000" rows="2" :placeholder="t('什么新证据或结果会让你重新考虑这个决定。', 'The new evidence or result that would make you revisit this choice.')"></textarea></label>
      </fieldset>
      <section v-if="conflict" class="decision-conflict" :aria-label="t('需要复核的当前决定', 'Current choices to review')"><h3>{{ t('研究已经变了', 'The research has changed') }}</h3><p>{{ t('你的草稿留着。采纳之前先看一眼当前的决定和实验室背景。', 'Your draft is preserved. Review the current choices and lab context before adopting it.') }}</p><details v-for="choice in currentChoices" :key="choice.id"><summary>{{ choice.title }}</summary><p class="input-note-text">{{ choice.payload.answer || choice.payload.rationale }}</p><p v-if="choice.payload.answer && choice.payload.rationale" class="input-note-text subtle">{{ choice.payload.rationale }}</p></details><p v-if="!currentChoices.length">{{ t('目前没有生效的决策记录。', 'No active decisions are currently recorded.') }}</p><h4 v-if="currentNotes.length">{{ t('当前实验室背景', 'Current lab context') }}</h4><details v-for="note in currentNotes" :key="note.id"><summary>{{ note.title }} · v{{ note.version }}</summary><p class="input-note-text">{{ note.text }}</p><p v-if="note.basis" class="input-note-text subtle">{{ note.basis }}</p></details><details v-if="latestDirection"><summary>{{ t('最新的研究方向', 'Latest research direction') }}</summary><p class="input-note-text">{{ latestDirection.text }}</p></details><p v-if="replacedElsewhere">{{ t('这个决定已经被改过或撤回了。关掉这里，从“你的输入”打开当前的那条。', 'This choice was already revised or withdrawn. Close the editor and open the current decision from Your input.') }}</p><button v-else type="button" class="quiet" @click="useCurrentContext">{{ t('我已经看过更新后的背景', 'I reviewed the updated context') }}</button></section>
      <p class="decision-effect">{{ busy ? t('保存会暂停当前回复，让它按你更新后的决定继续。', 'Saving pauses the current response so it can continue with your updated choice.') : t('保存后会影响之后的回复，已有报告会被标记为需要复核。', 'Saving guides future responses and marks existing reports for review.') }}{{ decision ? t('上一个决定保留在历史里；关联的构建可能需要重看。', ' The previous decision stays in history; linked constructs may need revisiting.') : '' }}</p>
      <footer><button type="submit" class="primary" :disabled="saving || !!conflict || (!pending && !valid)"><Save :size="15" />{{ saving ? t('正在保存…', 'Saving…') : pending ? t('查看保存状态', 'Check save status') : decision ? t('保存修改后的决策', 'Save revised decision') : t('保存决策', 'Save decision') }}</button><button type="button" class="text-button" :disabled="saving" @click="close()">{{ t('留着草稿并关闭', 'Keep draft & close') }}</button><button v-if="!pending" type="button" class="text-button decision-discard" :disabled="saving" @click="close(true)">{{ t('丢弃', 'Discard') }}</button></footer>
    </form>
  </dialog></Teleport>
</template>
