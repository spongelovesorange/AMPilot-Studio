<script setup lang="ts">
import { computed, ref } from 'vue';
import { progressSummary, type TurnGuidance } from '../lib/turn-guidance.ts';
import { inReadersLanguage } from '../lib/display-text.ts';
import { ChevronDown, Pencil, ArrowUpRight } from './icons';
import { hasDesignWorkflow, researchOrientation } from '../lib/research-orientation';
type Row = Record<string, any>;
const props = defineProps<{ state: Row; zh?: boolean; guide: TurnGuidance | null }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ guide: [id?: string]; input: [id?: string]; goal: [note: Row | null, text: string]; message: [id: string]; document: [id: string]; research: [id: string]; decision: [row: Row]; discuss: [text: string] }>();
const expanded = ref(false), overview = computed(() => researchOrientation(props.state));
// Which phase the researcher has opened, if any. One at a time: opening a second closes the
// first, because two open groups is the wall again in miniature.
const openPhase = ref('');
// Where this design has got to. A researcher never had to know there were stages
// -- this is how they see one is missing without being handed the list first.
const designWorkflow = computed(() => hasDesignWorkflow(props.state));
const pipeline = computed<Row[]>(() => designWorkflow.value ? props.state?.pipeline || [] : []);
const summary = computed(() => progressSummary(props.state));
const started = computed(() => summary.value.applicable.some(step => step.done || step.recorded));
const stepName = computed(() => inReadersLanguage(
  props.guide?.kind === 'review' ? props.guide.next : summary.value.next, 'name', props.zh));
const currentKey = computed(() => summary.value.next?.key);
// The five phases the field's own reviews describe, each carrying its stages. The bar shows
// phases; the stages live inside one until it is opened.
const phases = computed(() => {
  const rows: Row[] = props.state?.phases || [];
  return rows.map(phase => {
    const stages = pipeline.value.filter(stage => stage.phase === phase.key);
    const counts = stages.filter(stage => stage.applicable !== false);
    return {
      ...phase,
      // Spreading a Record<string, any> does not carry its index signature into the
      // inferred type, so every phase.key in the template below was an error even
      // though the value is there at runtime. Naming it costs nothing and types it.
      key: phase.key as string,
      name: props.zh ? phase.name_zh : phase.name_en,
      stages,
      done: counts.length > 0 && counts.every(stage => stage.done),
      savedLater: counts.some(stage => stage.recorded && !stage.done),
      finished: counts.filter(stage => stage.done).length,
      total: counts.length,
    };
  }).filter(phase => phase.stages.length);
});
const currentPhase = computed(() => {
  const open = phases.value.find(phase => phase.stages.some(stage => stage.key === currentKey.value));
  return (open || phases.value[phases.value.length - 1] || {}).key || '';
});
function stageEvidence(stage: Row) {
  return (props.zh ? stage.evidence_zh : stage.evidence_en) || stage.evidence || '';
}
// What an open stage is still waiting on, when the answer is more useful than what the stage
// is about. A researcher who had chosen 重组表达 read a blank cell beside 生产路线 and a bar at
// 10/12; the cell can say 你选了重组表达；还差它要做出来的东西.
function stageOpenBecause(stage: Row) {
  const reason = (props.zh ? stage.open_because_zh : stage.open_because_en) || '';
  if (stage.recorded && !stage.done) return t('已有记录，尚未完成。', 'Recorded, still open. ') + reason;
  return reason;
}
function stageNotApplicable(stage: Row) {
  return (props.zh ? stage.not_applicable_because_zh || stage.not_applicable_because : stage.not_applicable_because_en)
    || t('这一轮用不到', 'not needed for this request');
}
function stageTitle(stage: Row) {
  const name = props.zh ? stage.name_zh : stage.name_en;
  // Both halves in one language. This read "Production route — 已比较或绘制生产路线".
  const evidence = (props.zh ? stage.evidence_zh : stage.evidence_en) || stage.evidence;
  if (stage.done) return name + ' — ' + (evidence || t('已完成', 'done'));
  if (stage.applicable === false) return name + ' — ' + stageNotApplicable(stage);
  return name + ' — ' + (stageOpenBecause(stage) || (props.zh ? stage.gives_zh : stage.gives_en));
}
function recent(row: Row) { if (row.type === 'document') emit('document', row.id); else if (row.type === 'research') emit('research', row.id); else emit('input', row.id); }
function question(row: Row) { if (row.type === 'note') emit('input', row.id); else if (row.type === 'question') { expanded.value = false; openPhase.value = ''; emit('guide', row.id); } }
</script>
<template>
  <section class="research-overview" :aria-label="t('研究概览', 'Research overview')">
    <button class="overview-toggle" :aria-expanded="expanded" aria-controls="research-overview-body" @click="expanded = !expanded"><span><strong>{{ t('研究概览', 'Research overview') }}</strong><small>{{ t(`已记录 ${overview.decisions.length} 项决策`, `${overview.decisions.length} recorded ${overview.decisions.length === 1 ? 'decision' : 'decisions'}`) }}<template v-if="overview.questions.length"> · {{ t(`待回答 ${overview.questions.length} 个问题`, `${overview.questions.length} open ${overview.questions.length === 1 ? 'question' : 'questions'}`) }}</template><template v-if="overview.answers.length"> · {{ t(`已回答 ${overview.answers.length} 个问题`, `${overview.answers.length} answered`) }}</template><template v-if="overview.workingQuestions.length"> · {{ t(`计划中 ${overview.workingQuestions.length} 个问题`, `${overview.workingQuestions.length} plan ${overview.workingQuestions.length === 1 ? 'question' : 'questions'}`) }}</template></small></span><ChevronDown :size="16" :class="{ rotated: expanded }" /></button>
    <!-- Twelve stage names at equal weight, each with a dot, wrapping to two lines: that is a
         wall, and none of it could be clicked. Five phases is something a researcher can hold,
         and the grouping is the field's own -- discovery and framing, design, computational
         prediction and optimisation, what it takes to make and use, and the handoff. Clicking
         a phase opens the stages inside it with the evidence that made each one count. -->
    <div v-if="started" class="phase-row">
      <ol class="phases" :aria-label="t('设计进度', 'Design progress')">
        <li v-for="phase in phases" :key="phase.key" :style="{ flexGrow: phase.stages.length }"
          :class="{ done: phase.done, current: phase.key === currentPhase, open: phase.key === openPhase }">
          <button :aria-label="phase.name + ' ' + phase.finished + '/' + phase.total" :aria-expanded="phase.key === openPhase" :aria-controls="'phase-' + phase.key"
            @click="openPhase = openPhase === phase.key ? '' : phase.key">
            <span class="phase-bar"><i v-for="stage in phase.stages" :key="stage.key"
              :title="stageTitle(stage)"
              :class="{ done: stage.done, 'not-applicable': stage.applicable === false,
                        gap: summary.gaps.has(stage.key), recorded: stage.recorded && !stage.done,
                        current: stage.key === currentKey && !summary.gaps.has(stage.key),
                        waiting: stage.key === currentKey && state.next_step?.key === currentKey && state.next_step?.needs_the_researcher }"></i></span>
            <span class="phase-name">{{ phase.name }}</span>
            <span class="phase-count">{{ phase.finished }}/{{ phase.total }}<span v-if="phase.savedLater" class="later-result"> · {{ t('已有记录', 'Recorded') }}</span></span>
          </button>
        </li>
      </ol>
      <span class="phase-total">{{ summary.finished }}/{{ summary.applicable.length }} <i>{{ t('步', 'steps') }}</i></span>
    </div>
    <dl v-if="openPhase" :id="'phase-' + openPhase" class="phase-stages">
      <template v-for="stage in (phases.find(p => p.key === openPhase)?.stages || [])" :key="stage.key">
        <dt :class="{ done: stage.done, 'not-applicable': stage.applicable === false }">
          {{ zh ? stage.name_zh : stage.name_en }}</dt>
        <dd :class="{ released: !stage.done && stage.applicable !== false && stageOpenBecause(stage) }">{{ stage.done ? stageEvidence(stage)
          : stage.applicable === false ? stageNotApplicable(stage)
          : (stageOpenBecause(stage) || (zh ? stage.gives_zh : stage.gives_en)) }}</dd>
      </template>
    </dl>
    <!-- Where this software stops. The field's next phase is experimental validation, and
         nothing here does it; saying so is more honest than letting the handoff read as the
         end of the work. -->
    <p v-if="started && !summary.open.length && !guide" class="phase-after">
      {{ t('下一段是湿实验验证 · 不在这个软件里', 'Next is experimental validation · not in this software') }}</p>
    <p v-if="guide" class="next-step">
      <template v-if="guide.kind === 'question'">
        <strong>{{ t('有问题需要你回答', 'Your input is needed') }}</strong>
        <button class="text-button" @click="expanded = false; openPhase = ''; emit('guide')">{{ t('去回答', 'Go to question') }} <ArrowUpRight :size="13" /></button>
      </template>
      <template v-else-if="guide.reply?.issues.length">
        <strong>{{ t('问答卡未能显示', 'Question cards unavailable') }}</strong>
        <button class="text-button" @click="expanded = false; openPhase = ''; emit('guide')">{{ t('查看原因', 'See why') }} <ArrowUpRight :size="13" /></button>
      </template>
      <template v-else-if="guide.reply?.previous">
        <strong>{{ t('已保存你的回答', 'Your reply is saved') }}</strong>
        <button class="text-button" @click="expanded = false; openPhase = ''; emit('guide')">{{ t('查看回答', 'View answer') }} <ArrowUpRight :size="13" /></button>
      </template>
      <template v-else-if="guide.reply">
        <strong>{{ t('可以回复上一条消息', 'Reply to the latest message') }}</strong>
        <button class="text-button" @click="expanded = false; openPhase = ''; emit('guide')">{{ t('去回复', 'Go to reply') }} <ArrowUpRight :size="13" /></button>
      </template>
      <template v-else>
        <strong v-if="summary.gaps.size">{{ t(`仍有 ${summary.gaps.size} 个较早的步骤未完成`, `${summary.gaps.size} earlier ${summary.gaps.size === 1 ? 'step is' : 'steps are'} still open`) }}</strong>
        <strong v-else>{{ t('下一步', 'Next') }} · {{ stepName }}</strong>
        <button class="text-button" @click="expanded = false; openPhase = ''; emit('guide')">{{ t('查看未完成项', 'Review open steps') }} <ArrowUpRight :size="13" /></button>
      </template>
    </p>
    <div v-if="expanded" id="research-overview-body" class="overview-body">
      <div class="overview-goal"><span class="eyebrow">{{ overview.goal.label }}</span><p>{{ overview.goal.text || t('准备好后可以添加目标。', 'Add a goal when you are ready.') }}</p><div><button class="text-button" @click="emit('goal', overview.goal.note, overview.goal.text)"><Pencil :size="13" />{{ t('编辑研究目标', 'Edit research goal') }}</button><button v-if="overview.openingId" class="text-button" @click="emit('message', overview.openingId)">{{ t('最初的问题', 'Original question') }}<ArrowUpRight :size="13" /></button></div></div>
      <div class="overview-columns">
        <section><h3>{{ t('你的决策', 'Your decisions') }}</h3><button v-for="decision in overview.decisions" :key="decision.id" class="overview-record" @click="emit('decision', decision)">{{ decision.title }}<ArrowUpRight :size="13" /></button><p v-if="!overview.decisions.length" class="subtle">{{ t('尚未单独记录决策。', 'No formal decisions recorded.') }}</p><details v-if="overview.answers.length"><summary>{{ t('你更早的回答', 'Your earlier answers') }} · {{ overview.answers.length }}</summary><button v-for="answer in overview.answers" :key="answer.id" class="overview-record" @click="answer.messageId && emit('message', answer.messageId)"><span>{{ answer.title }}<small>{{ answer.question }}</small></span></button><small>{{ t('回答可能是澄清、拒绝或改变方向；并非全部都是已采纳的研究选择。', 'Answers may clarify, decline or redirect; they are not all adopted research choices.') }}</small></details><h3>{{ t('你的限制条件', 'Your constraints') }}</h3><button v-for="note in overview.constraints" :key="note.id" class="overview-record" @click="emit('input', note.id)">{{ note.text }}<ArrowUpRight :size="13" /></button><p v-if="!overview.constraints.length" class="subtle">{{ t('没有单独保存的限制条件备注。', 'No separately saved constraint notes.') }}</p><details v-if="overview.workingConstraints.length"><summary>{{ t("AMPilot工作计划中的限制条件", "Constraints in AMPilot's working plan") }}</summary><ul><li v-for="constraint in overview.workingConstraints" :key="constraint">{{ constraint }}</li></ul><small>{{ t('请对照你自己的要求核实这些内容。', 'Check these against your own requirements.') }}</small></details></section>
        <section><h3>{{ t('待解决的问题', 'Open questions') }}</h3><button v-for="q in overview.questions" :key="q.id" class="overview-record" @click="question(q)">{{ q.title }}<ArrowUpRight :size="13" /></button><p v-if="!overview.questions.length" class="subtle">{{ t('没有单独保存的问题。请查看下方的工作计划与暂缓问题。', 'No separately saved questions. Check the working plan and deferred questions below.') }}</p><details v-if="overview.workingQuestions.length"><summary>{{ t('工作计划中的问题', 'Questions in the working plan') }}</summary><ul><li v-for="q in overview.workingQuestions" :key="q">{{ q }}</li></ul><small>{{ t('请对照后续的回答核实；这些问题并非都会阻塞当前工作。', 'Check against later answers; these do not all block the current work.') }}</small></details><details v-if="overview.deferredQuestions.length"><summary>{{ t('已暂缓 · 不阻塞本次交付', 'Deferred · not blocking this delivery') }}</summary><ul><li v-for="q in overview.deferredQuestions" :key="q">{{ q }}</li></ul></details><h3>{{ t('最近保存', 'Recently saved') }}</h3><button v-for="item in overview.recent" :key="item.id" class="overview-record overview-recent" @click="recent(item)"><span>{{ item.title }}<small>{{ item.detail }} · v{{ item.version }}</small></span><ArrowUpRight :size="13" /></button><p v-if="!overview.recent.length" class="subtle">{{ t('随着研究推进，你的材料会显示在这里。', 'Your materials will appear here as the research develops.') }}</p></section>
      </div>
      <button class="text-button" @click="emit('discuss', t('帮我继续这项研究。请使用我们已保存的材料和我最近的输入，说明我们已经决定了什么、还有哪些不确定，以及在我现有授权范围内下一步有意义的行动。当信息足够时完成已请求的工作；只在真正遇到阻碍时才提问。请区分我已记录的选择和你的建议。不要自动推进到生成或新的路线。', 'Help me pick up this research. Use our saved materials and my latest input to explain what we have decided, what remains uncertain, and the next useful action within my existing authorization. Complete already-requested work when sufficient information is available; ask only about a genuine blocker. Distinguish my recorded choices from your proposals. Do not automatically advance to generation or a new route.'))">{{ t('一起继续这项研究', 'Pick this up together') }}<ArrowUpRight :size="14" /></button>
    </div>
  </section>
</template>
