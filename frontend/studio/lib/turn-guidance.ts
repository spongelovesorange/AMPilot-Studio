import { hasDesignWorkflow } from './research-orientation.ts';
import { questionIsReady } from './question-timeline.ts';

type Row = Record<string, any>;

/** A later saved result is evidence for that step only. */
export function progressSummary(state: Row) {
  const stages: Row[] = hasDesignWorkflow(state) ? state.pipeline || [] : [];
  const applicable = stages.filter(stage => stage.applicable !== false);
  const finished = applicable.filter(stage => stage.done).length;
  const open = applicable.filter(stage => !stage.done);
  const lastRecord = applicable.reduce((last, stage, i) => stage.done || stage.recorded ? i : last, -1);
  const gaps = new Set(applicable.filter((stage, i) => i < lastRecord && !stage.done && !stage.recorded).map(stage => stage.key));
  // Show the actual gaps as topics. Deferred records stay visible in the
  // overview without asking the user to repeat a saved step.
  const topics = open.filter(row => !['earlier_steps', 'open_group'].includes(row.blocked_reason));
  const next = topics.find(step => step.key === state.next_step?.key) || topics[0] || open[0];
  return { applicable, finished, open, topics, gaps, next };
}

/** Retain the saved text for copying and history. Only hide a verified
 * automatic navigation line when the same reply already asks for input. */
export function displayedReply(message: Row, prompt?: Row | null): string {
  const suffix = prompt?.automatic_footer;
  if (typeof suffix === 'string' && suffix && prompt?.task_id === message.task_id
    && prompt?.message_id === message.id && message.text?.endsWith(suffix)) {
    return message.text.slice(0, -suffix.length);
  }
  return message.text;
}

export function turnGuidance(state: Row, unavailable = false) {
  const tasks: Row[] = state.tasks || [];
  const questions: Row[] = (state.questions || []).filter((q: Row) => q.status === 'pending');
  const latest = tasks.at(-1);
  if (unavailable || tasks.some(task => ['queued', 'running'].includes(task.status))
    || !latest || !['completed', 'waiting'].includes(latest.status)) return null;
  if (questions.length) {
    const ready = questions.filter(q => q.id && questionIsReady(q, tasks));
    const target = ready.find(q => q.task_id === latest.id) || ready[0];
    return target ? { kind: 'question' as const, id: target.id as string } : null;
  }
  if (state.proposals?.some((p: Row) => p.status === 'pending')) return null;
  const progress = progressSummary(state);
  // An SSE update can arrive before the snapshot containing its question.
  // Do not attach an old prompt to a newer message or retry.
  const last = state.messages?.at(-1);
  const hint = state.reply_prompt;
  const reply = hint && hint.task_id === latest.id && hint.message_id === last?.id
    && last?.role === 'assistant' && last.task_id === latest.id && latest.status === 'completed'
    ? { messageId: String(last.id), question: String(hint.question || ''), topic: String(hint.topic || ''),
        issues: (Array.isArray(hint.delivery_issues) ? hint.delivery_issues : []) as Row[],
        options: Array.isArray(hint.options) ? hint.options : [], previous: hint.previous || null } : null;
  // A reply closes the invitation to discuss a topic, never the underlying task.
  const answered = new Set((state.discussion_replies || []).map((row: Row) => row.topic).filter(Boolean));
  const open = (progress.topics.length ? progress.topics : progress.open).filter(row =>
    ![row.name, row.name_en, row.name_zh].some(value => answered.has(value)));
  if (!reply && (!open.length || (!progress.finished && !state.next_step))) return null;
  const next = open.includes(progress.next) ? progress.next : open[0];
  return { kind: 'review' as const, ...progress, reply, open, next,
    waiting: reply ? !reply.previous : !!state.next_step?.needs_the_researcher && state.next_step.key === next?.key };
}

export type TurnGuidance = NonNullable<ReturnType<typeof turnGuidance>>;

/** Intercept only a bare navigation request in an ambiguous state. */
export function needsClarification(text: string, guide: TurnGuidance | null) {
  if (!guide || !/^(?:continue|go on|next|继续|下一步|往下|接着来)[.!?。！？]*$/iu.test(text.trim())) return false;
  return guide.kind === 'question' || guide.gaps.size > 0 || guide.open.length > 1 || guide.waiting;
}

/** Only fixed reason codes and numeric bounds may leave the conversation. */
export function cardDiagnostic(issues: Row[]) {
  return ['AMPilot · question display', ...issues.map(row => {
    if (row.code === 'clarification_limit') return 'clarification_limit';
    if (row.code === 'option_too_long' && [row.option, row.size, row.limit].every(Number.isSafeInteger))
      return `option_too_long option=${row.option} length=${row.size} limit=${row.limit}`;
    return 'card_unavailable';
  })].join('\n');
}
