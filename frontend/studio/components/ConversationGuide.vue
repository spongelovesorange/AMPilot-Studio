<script setup lang="ts">
import { computed, ref } from 'vue';
import ResearchQuestion from './ResearchQuestion.vue';
import { inReadersLanguage } from '../lib/display-text.ts';
import { cardDiagnostic, type TurnGuidance } from '../lib/turn-guidance.ts';

const props = defineProps<{
  guide: Extract<TurnGuidance, {kind: 'review'}>;
  zh: boolean;
  hasDraft: boolean;
  clarify: boolean;
  busy: boolean;
  submitting: boolean;
}>();
const emit = defineEmits<{ copy: [text: string]; compose: [suggestion?: string]; reply: [messageId: string, text: string, choice: string] }>();
const t = (zh: string, en: string) => props.zh ? zh : en;
const more = ref(false);
const choosingTopic = ref(false);
const reply = computed(() => props.guide.reply);
const otherTopics = computed(() => props.guide.open.filter(row =>
  !reply.value?.topic || ![row.name, row.name_en, row.name_zh].includes(reply.value.topic)));
const revising = ref(false);
// A card that failed to publish is a display problem, not the end of the work. The options
// stay out of the interface -- the store rejected them and never validated them -- but the
// box that says so used to be the whole turn: a diagnostic, one button that focused an empty
// text field, and nothing naming a step. A researcher hit exactly that on 2026-12-23 and the
// run stopped there, with formulation and handoff never done. So the diagnostic becomes a
// banner and the open steps below it stay reachable, as they are after any other turn.
const blocked = computed(() => !!reply.value?.issues.length);
const card = computed(() => {
  const r = reply.value;
  if (!r || r.issues.length) return null;
  const title = r.question || (r.topic
    ? (r.options.length ? t(`关于“${r.topic}”，你想怎么选？`, `What would you prefer for “${r.topic}”?`)
      : t(`关于“${r.topic}”，你想怎么回复？`, `How would you like to respond about “${r.topic}”?`))
    : r.options.length ? t('你倾向于哪一项？', 'Which option do you prefer?') : t('你想怎么回复？', 'How would you like to respond?'));
  return { id: 'discussion-' + r.messageId, title, status: 'pending',
    payload: { question_kind: 'discussion', options: r.options, previous: r.previous,
      why: r.question && r.topic ? r.topic : '' } };
});
function sendReply(text: string, choice: string) {
  if (reply.value) emit('reply', reply.value.messageId, text, choice);
}
const topic = ref('');
const selected = computed(() => otherTopics.value.find(row => row.key === topic.value));
const shown = computed(() => more.value ? otherTopics.value : otherTopics.value.slice(0, 3));
function toggleList() {
  more.value = !more.value;
  if (!more.value && selected.value && !shown.value.includes(selected.value)) topic.value = '';
}
const name = (row: Record<string, any>) => inReadersLanguage(row, 'name', props.zh) || t('未命名步骤', 'Untitled step');
const reason = (row: Record<string, any>) => inReadersLanguage(row, 'open_because', props.zh);
const draftLabel = computed(() => {
  if (props.clarify) return t('改为起草提问', 'Replace with a question');
  if (props.hasDraft) return t('在草稿后追加提问', 'Add a question to my draft');
  return selected.value ? t('就这项起草提问', 'Draft a question about this') : t('帮我起草提问', 'Draft a question about my options');
});
const suggestion = computed(() => selected.value ? t(
  `我想先讨论“${name(selected.value)}”。还有什么需要我确认？请解释各个选项和取舍，等我回复后再做更改。`,
  `Let’s discuss “${name(selected.value)}”. What is still undecided? Explain the options and trade-offs, and wait for my reply before making changes.`,
) : t(
  '请先梳理哪些内容已保存、哪些还需要我确认。请一次问一个问题，列出可选项和各自的取舍，等我回复后再做更改。',
  'Summarize what is saved and what still needs my input. Ask one question at a time, explain the options and trade-offs, and wait for my reply before making changes.',
));
</script>

<template>
  <section id="conversation-guide" class="conversation-guide" tabindex="-1"
    :class="{ 'showing-card': card && !choosingTopic }"
    :aria-labelledby="card && !choosingTopic && (!reply?.previous || revising) ? card.id : 'guide-title'">
    <div v-if="reply && reply.issues.length" class="card-issues" role="status">
      <h3 id="guide-title">{{ t('部分问题未能显示为选择卡', 'Some questions could not be shown as cards') }}</h3>
      <p>{{ t('这轮回复已保存，以下问题仍未解决。', 'This reply was saved. The following questions remain open.') }}</p>
      <ol>
        <li v-for="(issue, index) in reply.issues" :key="index">
          <strong>{{ issue.question }}</strong>
          <p v-if="issue.code === 'option_too_long'">{{ t(
            `第 ${issue.option} 项的说明有 ${issue.size} 个字符，超过 ${issue.limit} 个字符的限制。重复提交同一张卡无法解决。`,
            `Option ${issue.option} has ${issue.size} characters in its description. The limit is ${issue.limit}. Retrying the same card won’t fix this.`) }}</p>
          <p v-else-if="issue.code === 'clarification_limit'">{{ t('已达到连续澄清问题的次数限制。', 'The limit on consecutive clarification questions was reached.') }}</p>
          <p v-else>{{ t('卡片未通过检查。', 'The card did not pass validation.') }}</p>
        </li>
      </ol>
      <div class="guide-actions">
        <button class="text-button" @click="emit('copy', cardDiagnostic(reply.issues))">{{ t('复制错误摘要', 'Copy error summary') }}</button>
      </div>
      <p class="guide-note">{{ t('错误摘要仅含错误类型和数字，不含对话正文。', 'The summary includes only error codes and numbers, with no chat text.') }}</p>
    </div>
    <div v-if="!blocked && reply && card && !choosingTopic" class="prose-reply">
      <div v-if="reply.previous && !revising" class="previous-reply">
        <p class="reply-topic">{{ t('已回答', 'Answered') }}{{ reply.topic ? ' · ' + reply.topic : '' }}</p>
        <h3 id="guide-title">{{ reply.question || t('你上次的回答', 'Your previous reply') }}</h3>
        <p class="saved-answer">{{ reply.previous.response }}</p>
        <button class="text-button" @click="revising = true">{{ t('修改回答', 'Change answer') }}</button>
      </div>
      <template v-else>
        <ResearchQuestion :key="card.id" :question="card" :busy="busy" :submitting="submitting"
          :language="zh ? 'zh' : 'en'" @reply="sendReply" />
        <button v-if="revising" class="text-button" @click="revising = false">{{ t('保留原回答', 'Keep previous answer') }}</button>
      </template>
      <button v-if="otherTopics.length" class="text-button other-topics" @click="choosingTopic = true">
        {{ t('查看其他未完成项', 'Review other open steps') }}
      </button>
    </div>
    <template v-if="blocked || !(reply && card && !choosingTopic)">
      <button v-if="reply && !blocked" class="text-button" @click="choosingTopic = false">{{ t('返回当前问题', 'Back to reply') }}</button>
      <h3 :id="blocked ? undefined : 'guide-title'" :class="{ 'after-issues': blocked }">
        {{ blocked ? t('你可以从这里继续', 'You can carry on from here')
                   : t('你想先讨论哪一项？', 'What would you like to review?') }}</h3>
      <p v-if="guide.gaps.size">{{ t('后面的步骤已有记录，以下事项仍未完成。', 'Later steps have saved results. These items are still open.') }}</p>
      <ol>
        <li v-for="row in shown" :key="row.key">
          <button class="guide-topic" :aria-pressed="topic === row.key" @click="topic = topic === row.key ? '' : row.key">
            <span>{{ name(row) }}</span><small v-if="reason(row)">{{ reason(row) }}</small>
          </button>
        </li>
      </ol>
      <button v-if="otherTopics.length > 3" class="text-button" :aria-expanded="more" @click="toggleList">
        {{ more ? t('收起', 'Show less') : t(`查看全部 ${otherTopics.length} 项`, `Show all ${otherTopics.length} open steps`) }}
      </button>
      <div class="guide-actions">
        <button class="guide-draft" @click="emit('compose', suggestion)">
          {{ draftLabel }}
        </button>
        <button class="text-button" @click="emit('compose')">{{ t('自己写回复', 'Write my own reply') }}</button>
      </div>
      <p class="guide-note">{{ t('选择主题只用于起草提问，不会记录为决定。', 'Picking a topic only shapes your draft. It records no decision.') }}</p>
    </template>
  </section>
</template>

<style scoped>
.conversation-guide { padding: 16px 18px; margin: 14px 0 0; border: 1px solid var(--line); border-radius: 14px;
  background: var(--paper); font-size: 13px; line-height: 1.55; overflow-wrap: anywhere; }
.conversation-guide.showing-card { padding: 0; border: 0; background: transparent; }
.card-issues li { padding: 8px 0; border-top: 1px solid var(--line); }
.card-issues li strong { font-weight: 550; }
.card-issues li p { margin: 2px 0 0; }
.conversation-guide h3.after-issues { margin-top: 16px; padding-top: 14px; border-top: 1px solid var(--line); }
.previous-reply { border-top: 1px solid var(--line); padding-top: 14px; }
.previous-reply .saved-answer { white-space: pre-wrap; color: var(--ink); border-inline-start: 3px solid var(--accent); padding-inline-start: 12px; margin: 10px 0; }
.conversation-guide:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
h3 { font-size: 15px; font-weight: 600; margin: 0; }
p { margin: 4px 0 0; color: var(--muted); }
ol { margin: 9px 0 0; padding: 0; list-style: none; }
.guide-topic { display: flex; flex-wrap: wrap; align-items: baseline; width: 100%; background: transparent;
  text-align: start; padding: 6px 8px; border: 0; border-radius: 7px; color: var(--ink); }
.guide-topic span { font-weight: 500; }
.guide-topic span::before { content: ''; display: inline-block; width: 12px; height: 12px;
  margin-inline-end: 8px; vertical-align: -1px; border-radius: 50%; border: 1px solid var(--muted); }
.guide-topic[aria-pressed=true] span::before { border-color: var(--accent); background: var(--accent); box-shadow: inset 0 0 0 2px var(--paper); }
.guide-topic:hover, .guide-topic[aria-pressed=true] { background: var(--accent-soft); color: var(--accent); }
small { color: var(--muted); margin-inline-start: 8px; font-size: 12px; }
.reply-topic { color: var(--accent); font-weight: 500; margin: 0 0 5px; }
.other-topics { border-top: 1px solid var(--line); margin-top: 10px; padding-top: 10px; width: 100%; justify-content: flex-start; }
.guide-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 16px; margin-top: 10px; }
button { font-size: 13px; min-height: 34px; }
.guide-draft { color: var(--accent); font-weight: 500; text-align: left; background: color-mix(in srgb,var(--accent) 8%,transparent);
  padding: 7px 12px; border-radius: 9px; border: 1px solid color-mix(in srgb,var(--accent) 24%,transparent); }
.guide-draft:hover { background: color-mix(in srgb,var(--accent) 14%,transparent); }
.guide-note { margin-top: 8px; font-size: 12px; }
@media (max-width: 540px) {
  .conversation-guide { padding: 13px 14px; }
  .guide-actions { gap: 2px 12px; margin-top: 10px; }
  .guide-note { margin-top: 2px; }
}
</style>
