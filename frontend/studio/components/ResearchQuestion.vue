<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import UiIcon from './UiIcon.vue';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { LoaderCircle } from './icons';
import { chosenOption, composeDirection, validChoice, chosenSummary } from '../lib/workspace-interaction';
import { excludedDeliverables, thisRound } from '../lib/brief-deliverables';
import { programQuestionText } from '../lib/display-text';
const props = withDefaults(defineProps<{ question: Record<string, any>; busy: boolean; submitting?: boolean; preview?: boolean; language?: 'zh' | 'en' }>(), { submitting: false, preview: false });
const zh = computed(() => props.language ? props.language === 'zh' : /[\u3400-\u9fff]/u.test(props.question.title));
const t = (cn: string, en: string) => zh.value ? cn : en;
const isDiscussion = computed(() => props.question.payload.question_kind === 'discussion');
const questionText = (value: unknown) => isDiscussion.value ? String(value ?? '') : programQuestionText(value, zh.value);
const deferAnswer = computed(() => props.question.payload.question_kind === 'decision' ? t('暂不选择，保留这些方案，先继续不依赖这项决定的工作。', 'Keep these alternatives open for now and continue work that does not depend on this choice.') : t('这一点我还不确定。请保留为未知，说明你的暂定建议，并继续目前能做的工作。', 'I am not sure yet. Keep this unknown, explain a provisional recommendation, and continue the work that is possible now.'));
const emit = defineEmits<{ reply: [answer: string, choice: string]; answer: [answer: string, approvedDeliverables?: string[]];
                          decide: [seed: Record<string, any>] }>();
const choice = ref(''), context = ref(''), restored = ref(false), notes = ref<HTMLTextAreaElement>();
const answer = computed(() => composeDirection(choice.value, context.value));
// The third approval decision. The established contract is approve, edit or reject, and
// only approve and reject existed here: a design brief could be taken whole or argued with
// in prose. A researcher who asked for candidates and an evaluation was shown a brief that
// also promised a formulation and approved it without noticing, because the list was
// something to read rather than something to change.
//
// Everything the brief proposes for this round starts kept, so approving unchanged is still
// one click. What they leave checked is what the approved scope records -- which is what
// decides, later and on its own, which tools the turn is even offered.
const dropped = ref<string[]>([]);
const thisRoundItems = computed<string[]>(() => thisRound(props.question.payload.design_brief));
const proposesGeneration = computed(() => (props.question.payload.design_brief?.deliverables || []).includes('candidates'));
const keeping = computed(() => thisRoundItems.value.filter(item => !dropped.value.includes(item)));
function toggleDeliverable(item: string) {
  dropped.value = dropped.value.includes(item)
    ? dropped.value.filter(entry => entry !== item)
    : [...dropped.value, item];
}
// Only when they changed it. Omitted means "as proposed", which keeps every brief that was
// approved before this existed reading exactly as it did.
const approvedDeliverables = computed<string[] | undefined>(() =>
  dropped.value.length
    ? [...keeping.value, ...(props.question.payload.design_brief?.later_rounds || [])]
    : undefined);
// This box had no key handler at all, so Enter inserted a newline and nothing else. A
// researcher typed their answer here, pressed Enter, and the turn simply did not move --
// the composer below sends on Enter, and two text boxes on the same screen behaved
// differently with nothing to tell them apart. Same rule as the composer: Enter sends,
// Shift+Enter is a newline, and the same guard the Continue button uses decides whether
// there is anything to send.
function answerKey(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  submitAnswer();
}
function submitAnswer() {
  if (props.busy || props.submitting || !answer.value) return;
  if (isDiscussion.value) emit('reply', answer.value, choice.value);
  else emit('answer', answer.value, approvedDeliverables.value);
}
const DELIVERABLES: Record<string, [string, string]> = {
  candidates: ['候选序列', 'candidates'], evaluation: ['本地评估', 'evaluation'],
  formulation: ['制剂方案', 'formulation'], interactive_map: ['质粒构建图', 'plasmid map'],
  experiment_plan: ['实验排程', 'experiment plan'], illustrated_report: ['图文报告', 'illustrated report'],
};
function deliverableNames(list: unknown) {
  if (!Array.isArray(list)) return String(list ?? '');
  return list.map(item => (DELIVERABLES[item] ? (zh.value ? DELIVERABLES[item][0] : DELIVERABLES[item][1]) : item)).join(zh.value ? '、' : ', ');
}
const chosenLabel = computed(() => chosenOption(props.question.response, props.question.payload.options || []));
const chosen = computed(() => chosenSummary(props.question.response, props.question.payload.options || []));
const savedScope = computed(() => Array.isArray(props.question.payload.approved_deliverables)
  ? props.question.payload.approved_deliverables as string[] : undefined);
const scopeSummary = computed(() => savedScope.value === undefined ? '' : savedScope.value.length
  ? t('实际保留的交付：', 'Deliverables kept: ') + deliverableNames(savedScope.value)
  : t('所有交付项已取消；本轮不执行设计步骤。', 'All deliverables were unchecked; no design step was approved.'));
// Translate the full saved description before shortening it. A shortened Chinese
// string no longer matches its legacy translation and otherwise leaks back in.
const displayedChoice = computed(() => chosenSummary(chosenLabel.value,
  (props.question.payload.options || []).map((option: Record<string, any>) =>
    ({ ...option, description: questionText(option.description) }))));
// What they actually said, when it was not one of the offered labels: "Answered"
// on its own tells the reader nothing about a turn that shaped everything below it.
// Prefilled from the exchange itself: the question that was asked is the title, what the
// researcher said is the answer, and the option they picked is the reasoning if they picked
// one. A decision form that opens empty is one more thing to write.
const decisionSeed = computed(() => ({
  title: props.question.title,
  // The label alone is what the collapsed row used to show, and a decision recorded as
  // "就按这个方案" carries that pointer into the report and the handoff, where the card it
  // pointed at is not even on the page. The option's own description is the substance.
  answer: scopeSummary.value ? `${chosenLabel.value || props.question.response} — ${scopeSummary.value}` : (chosen.value.label && chosen.value.detail
    ? chosen.value.label + ' — ' + chosen.value.detail
    : chosenLabel.value) || props.question.response || '',
  rationale: chosenLabel.value && props.question.response && props.question.response !== chosenLabel.value
    ? props.question.response : '',
}));
// The ones they did not pick. Kept, because "why not the other two" is the question a
// reader comes back with, and folded, because it is not what they came back for first.
const otherOptions = computed(() => (props.question.payload.options || [])
  .filter((option: Record<string, any>) => option.label !== chosenLabel.value));
const responseExcerpt = computed(() => {
  const text = String(props.question.response || '').replace(/\s+/g, ' ').trim();
  return text.length > 34 ? text.slice(0, 34) + '…' : text;
});
const key = computed(() => 'ampilot.question-draft.' + props.question.id);
function persist() {
  if (props.preview) return;
  try { if (props.question.status !== 'pending' || (!answer.value && !dropped.value.length)) localStorage.removeItem(key.value); else localStorage.setItem(key.value, JSON.stringify({ choice: choice.value, context: context.value, dropped: dropped.value })); } catch { /* The choice stays usable if storage is unavailable. */ }
}
watch(() => props.question.id, () => {
  choice.value = ''; context.value = ''; dropped.value = []; restored.value = false;
  if (props.preview || props.question.status !== 'pending') return;
  try {
    const raw = localStorage.getItem(key.value);
    const previous = props.question.payload.previous;
    if (isDiscussion.value && !raw && previous) {
      // Change answer keeps both the selected option and its qualifications editable.
      choice.value = validChoice(previous.choice, props.question.payload.options || []);
      context.value = previous.response.slice(choice.value.length).trim();
      return;
    }
    const draft = JSON.parse(raw || '{}');
    choice.value = validChoice(draft.choice, props.question.payload.options || []);
    context.value = typeof draft.context === 'string' ? draft.context : '';
    dropped.value = Array.isArray(draft.dropped) ? thisRoundItems.value.filter(item => draft.dropped.includes(item)) : [];
    restored.value = !!answer.value || !!dropped.value.length;
  } catch { /* Ignore an incomplete saved draft. */ }
}, { immediate: true });
watch([choice, context, dropped, () => props.question.status], persist);
onBeforeUnmount(persist);
</script>
<template>
  <section v-if="question.status === 'pending'" class="research-question" :aria-labelledby="question.id" :aria-busy="submitting">
    <div class="pilot-question-heading"><div><span class="eyebrow">{{ t('需要你的意见', 'Your input') }}</span><h3 :id="question.id">{{ questionText(question.title.split('\n')[0]) }}</h3></div></div>
    <p v-if="question.payload.why">{{ questionText(question.payload.why) }}</p>
    <p v-if="question.payload.recommendation" class="question-recommendation"><strong>{{ t('建议 · 尚未替你选择', 'Suggestion · your choice stays open') }}</strong>{{ questionText(question.payload.recommendation) }}</p>
    <div v-if="question.payload.options?.length" class="research-options" role="radiogroup" :aria-label="questionText(question.title.split('\n')[0])">
      <label v-for="option in question.payload.options" :key="option.label" :class="{ selected: choice === option.label }">
        <input type="radio" :name="question.id" :value="option.label" v-model="choice" :disabled="submitting"><span><strong>{{ questionText(option.label) }}</strong><small v-if="option.description">{{ questionText(option.description) }}</small></span><UiIcon name="check" v-if="choice === option.label" :size="15" class="question-check" aria-hidden="true" />
      </label>
    </div>
    <!-- The run the researcher is agreeing to, as fields rather than prose. A brief
         written as a paragraph kept omitting the length window, what the generator
         is conditioned on, or what comes back at the end. -->
    <dl v-if="question.payload.design_brief" class="design-brief-card">
      <!-- Six unlabelled key-value rows left a researcher asking what the card was
           for. The grouping is the point: what the generator is told, what it
           cannot be told and has to be filtered or measured afterwards, and what
           comes back. Reading the first two as one list is how a post-generation
           check gets mistaken for a guarantee. -->
      <p class="brief-title">{{ t('这一轮我打算怎么跑，跑之前给你过目',
        'What I plan to run, before I run it') }}</p>
      <template v-if="proposesGeneration">
      <p class="brief-group">{{ t('① 喂给生成器的', '① Told to the generator') }}</p>
      <div><dt>{{ t('批量', 'Batch') }}</dt><dd>{{ question.payload.design_brief.batch_size }}{{ t(' 条', '') }}</dd></div>
      <div><dt>{{ t('长度', 'Length') }}</dt><dd>{{ (question.payload.design_brief.length_range || []).join('–') }} {{ t('残基', 'aa') }}</dd></div>
      <div><dt>{{ t('约束', 'Constraints') }}</dt><dd>{{ question.payload.design_brief.generator_constraints }}</dd></div>
      <p class="brief-group">{{ t('② 生成器控制不了的 · 只能事后筛或做实验',
        '② Beyond the generator · filtered afterwards or measured') }}</p>
      <div><dt>{{ t('这些不是保证', 'Not guaranteed') }}</dt><dd>{{ question.payload.design_brief.post_generation_checks }}</dd></div>
      </template>
      <p class="brief-group">{{ t('分步交付的内容', 'Deliverables, one step at a time') }}</p>
      <p>{{ t('确认后先完成当前阶段，再展示结果和下一步选择。下列交付会保留在计划中，不会一次全部运行。',
        'Confirm starts the current step. You will see its results and the next choice before continuing. The deliverables below stay on your plan and run one step at a time.') }}</p>
      <div><dt>{{ t('交付', 'You get back') }}</dt><dd class="brief-deliverables">
        <label v-for="item in thisRoundItems" :key="item" :class="{ dropped: dropped.includes(item) }">
          <input type="checkbox" :checked="!dropped.includes(item)" :disabled="submitting"
                 @change="toggleDeliverable(item)">
          <span>{{ deliverableNames([item]) }}</span>
        </label>
        <small v-if="dropped.length">{{ t('取消勾选的不做，也不会写进这一轮的范围。',
          'Unchecked items are not done and do not enter this turn\'s scope.') }}</small>
      </dd></div>
      <div v-if="(question.payload.design_brief.later_rounds || []).length" class="brief-later">
        <dt>{{ t('等选定候选后', 'Once a candidate is chosen') }}</dt>
        <dd>{{ deliverableNames(question.payload.design_brief.later_rounds) }}<small>{{ t('（你要的，只是要先有候选才能做）', ' — still on your list; these need a candidate first') }}</small></dd>
      </div>
      <!-- An omission has to be as visible as an inclusion. One brief listed only
           candidates and an evaluation to a researcher who had asked for a
           formulation, a plasmid map, an experiment schedule and a written handoff;
           they approved it without noticing what was missing. -->
      <!-- Conditions the researcher set once in the project, surfacing where they are
           being applied. Without this a one-sentence request comes back carrying rules
           the reader never typed here and cannot trace. -->
      <div v-if="question.payload.design_brief.carried_from_project" class="brief-carried">
        <dt>{{ t('来自项目背景', 'From your project notes') }}</dt>
        <dd>{{ question.payload.design_brief.carried_from_project }}<small>{{ t('（在侧边栏「项目背景」里修改）', ' — change it under Project context in the sidebar') }}</small></dd>
      </div>
      <div v-if="excludedDeliverables(question.payload.design_brief.deliverables).length" class="brief-excluded">
        <dt>{{ t('这轮不含', 'Not in this run') }}</dt>
        <dd>{{ deliverableNames(excludedDeliverables(question.payload.design_brief.deliverables)) }}<small>{{ t('（如果你要，请在下面说一声）', ' — say so below if you want them') }}</small></dd>
      </div>
    </dl>
    <div class="question-context-label"><label :for="question.id + '-notes'">{{ choice ? t('补充情况或调整（可选）', 'Add context or a change (optional)') : !question.payload.options?.length ? t('你的回答', 'Your answer') : t('也可以直接说说你的情况', 'Or give your own direction') }}</label><button v-if="choice" class="text-button" @click="choice = ''; notes?.focus()" :disabled="submitting">{{ t('清除选择', 'Clear choice') }}</button></div>
    <textarea ref="notes" :id="question.id + '-notes'" v-model="context" rows="2" @keydown="answerKey" :placeholder="choice ? t('有什么需要补充或改变的？', 'Anything you would like to add or change?') : t('用自己的话回答，不需要懂专业术语…', 'Answer in your own words; no technical terms needed…')" :disabled="submitting"></textarea>
    <div class="question-footer"><small>{{ restored ? t('已恢复未发送的回答，请确认后继续。', 'Your unfinished answer was restored. Review it before continuing.') : choice ? t('将一起发送你的选择和补充内容。', 'Your choice and any added context will be sent together.') : isDiscussion ? t('发送后会保存在本次对话中。', 'Your reply will be saved in this chat.') : t('尚未替你选择，你可以随时改变方向。', 'Nothing is selected for you. You can always change direction.') }}</small><span class="question-actions"><button v-if="!isDiscussion && question.payload.question_kind !== 'execution'" class="quiet small-button question-defer" :disabled="busy || submitting" :title="question.payload.question_kind === 'decision' ? t('保留这些方案，先继续不依赖这项决定的工作。', 'Keep these alternatives open and continue the work that does not depend on this choice.') : t('把这一点留为未知，先继续现在能做的部分。', 'Leave this unknown and continue with the work that is possible now.')" @click="emit('answer', deferAnswer)"><UiIcon name="chevron-right" :size="13" />{{ question.payload.question_kind === 'decision' ? t('暂不选择', 'Not now') : t('还不确定', 'Not sure yet') }}</button><button class="primary small-button" :disabled="busy || submitting || !answer" @click="submitAnswer"><LoaderCircle v-if="submitting" class="spin" :size="14" />{{ submitting ? t('发送中…', 'Sending…') : isDiscussion ? t('发送回答', 'Send answer') : t('回答并继续', 'Continue') }}<UiIcon name="arrow-up-right" v-if="!submitting" :size="14" /></button></span></div>
  </section>
  <!-- An answered question used to collapse to one line, taking the question, the
       options and which one was chosen with it. The decision that shaped everything
       below then had no record in the conversation. Keep it, folded. -->
  <!-- Folded is right when a label was picked: "Answered · Surface coating" says it
       all. When nothing was picked it said only "Answered", and the options went
       behind the fold with it -- which is the one case where the next answer is
       most likely to proceed on one of them and name it. A live thread read
       "先按 B 缓释型" with no way to see what B was. So: folded when the summary
       carries the choice, open when it cannot. -->
  <section v-else-if="question.status === 'answered'" class="question-resolved-block">
    <!-- Not folded any more.
         It collapsed to one line -- "已回答 · <label>" -- which meant the question that
         shaped everything below it was invisible unless someone thought to open it, and the
         chosen option was then printed three times over: in that summary, again with a tick
         in the list, and again in the researcher's own message beside it. What a reader
         wants here is what they were asked and what they picked; the conversational-UI work
         on this puts the decision itself in the thread and the alternatives behind a
         disclosure, rather than the whole exchange behind one. -->
    <p class="question-resolved-title"><span class="resolved-mark"><UiIcon name="check" :size="12" />{{ t('已回答', 'Answered') }}</span>{{ questionText(question.title) }}</p>
    <p v-if="chosen.label" class="resolved-choice">
      <strong>{{ questionText(chosen.label) }}</strong><template v-if="scopeSummary"> — {{ scopeSummary }}</template><template v-else-if="displayedChoice.detail"> — {{ displayedChoice.detail }}</template>
    </p>
    <p v-else-if="question.response" class="resolved-choice resolved-choice--free">{{ question.response }}</p>
    <p v-if="!chosen.label && scopeSummary" class="resolved-choice">{{ scopeSummary }}</p>
    <details v-if="otherOptions.length" class="resolved-alternatives">
      <summary>{{ zh ? '另外 ' + otherOptions.length + ' 个选项' : otherOptions.length + ' other option' + (otherOptions.length > 1 ? 's' : '') }}</summary>
      <ul>
        <li v-for="option in otherOptions" :key="option.label">
          <strong>{{ questionText(option.label) }}</strong><template v-if="option.description"> — {{ questionText(option.description) }}</template>
        </li>
      </ul>
    </details>
    <!-- Offered here because this is where a decision was actually made. The generic
         "record as decision" button sits on every message, and eight turns of real
         choices -- order 001 and 002, not 003, no capping, 95 % HPLC -- left the
         decision count at zero, because nothing said which of them counted as one. -->
    <p class="question-resolved-decide">
      <button class="text-button" @click="emit('decide', decisionSeed)">
        <UiIcon name="check" :size="12" />{{ t('把这个答复记成决策', 'Record this answer as a decision') }}
      </button>
      <small>{{ t('记下来的决策会带着理由进入报告和交接文档；这个答复本身随时可以在对话里改。',
                  'A recorded decision carries its reasoning into the report and the handoff. The answer itself can be revised in the conversation at any time.') }}</small>
    </p>
  </section>
</template>

<style scoped>
.question-resolved-decide{display:flex;flex-direction:column;gap:2px;margin:8px 0 0}
.question-resolved-decide small{opacity:.75;line-height:1.4}
.question-resolved-block{font-size:12px;color:var(--text-secondary);margin:10px 0 0}
/* The question first, with a small mark saying it is settled -- not a summary line that
   has to be opened to reach the question. */
.question-resolved-title{margin:0 0 6px;font-size:13px;color:var(--ink);line-height:1.6}
.resolved-mark{display:inline-flex;align-items:center;gap:4px;margin-right:8px;
  font-size:12px;color:var(--muted);white-space:nowrap;vertical-align:baseline}
.resolved-mark svg{color:var(--ok)}

/* What they picked, on the accent rule that marks a researcher's own input everywhere else. */
.resolved-choice{margin:0;padding:1px 0 1px 11px;border-left:2px solid var(--accent);
  font-size:13px;line-height:1.65;color:var(--ink)}
.resolved-choice strong{font-weight:500}
.resolved-choice--free{white-space:pre-wrap;overflow-wrap:anywhere}

/* The alternatives are what a reader comes back with second, so they are one line until
   asked for. */
.resolved-alternatives{margin:8px 0 0;font-size:12px;color:var(--muted)}
.resolved-alternatives>summary{cursor:pointer;list-style:none;display:inline-flex;align-items:center;gap:5px}
.resolved-alternatives>summary::-webkit-details-marker{display:none}
.resolved-alternatives>summary::before{content:'▸';font-size:10px;transition:transform .15s var(--ease)}
.resolved-alternatives[open]>summary::before{transform:rotate(90deg)}
.resolved-alternatives>summary:hover{color:var(--secondary)}
.resolved-alternatives ul{margin:6px 0 0;padding-left:16px;line-height:1.65}
.resolved-alternatives li+li{margin-top:4px}
.question-resolved-note{margin:9px 0 0}
/* The action to record a decision was 15px, larger than the question it follows. */
.question-resolved-block .text-button{font-size:13px}
.design-brief-card{margin:10px 0 0;padding:10px 12px;background:var(--paper);border-left:3px solid var(--accent);font-size:12px;line-height:1.6}

.brief-deliverables { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; }
.brief-deliverables label { display: inline-flex; align-items: center; gap: 5px; cursor: pointer; }
.brief-deliverables input { accent-color: var(--accent, currentColor); cursor: pointer; }
/* Struck through rather than hidden: what they declined stays visible, so the card still
   shows the whole proposal and what they did to it. */
.brief-deliverables label.dropped span { text-decoration: line-through; opacity: .5; }
.brief-deliverables small { flex-basis: 100%; color: var(--secondary); font-size: 11.5px; }.design-brief-card>div{display:flex;gap:10px;align-items:baseline}
.design-brief-card dt{flex:0 0 118px;color:var(--text-secondary)}
.design-brief-card dd{margin:0;flex:1}
.design-brief-card .brief-excluded dd{color:var(--text-secondary)}
.design-brief-card .brief-carried dd{color:var(--text-secondary)}
/* Still wanted, so not dimmed the way "not in this run" is -- only the note under it. */
.design-brief-card .brief-later small{display:block;margin-top:2px;opacity:.8;color:var(--text-secondary)}
.design-brief-card .brief-carried small{display:block;margin-top:2px;opacity:.8}
.design-brief-card .brief-excluded small{opacity:.8}
.question-recommendation{border-left:3px solid var(--accent);padding:8px 12px;background:var(--paper);font-size:13px;line-height:1.6}.question-recommendation strong{display:block;font-size:12px;margin-bottom:4px}.question-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.question-defer{display:inline-flex;align-items:center;gap:4px;white-space:nowrap;font-size:12px;color:var(--text-secondary)}
.question-defer:hover:not(:disabled){color:var(--ink)}
</style>
