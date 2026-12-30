type Row = Record<string, any>;

/** A tool may save its question before the assistant finishes the same turn.
 * Answering it then cancels that turn and loses its explanation. */
export function questionIsReady(question: Row, tasks: Row[]): boolean {
  if (question.status !== 'pending') return true;
  const task = tasks.find(item => item.id === question.task_id);
  return !task || !['queued', 'running'].includes(task.status);
}

/** Cards without an assistant message still belong to their original turn.
 * Task status and the latest prompt must never determine their location. */
export function withQuestionTurns(messages: Row[], questions: Row[]): Row[] {
  const assistantTasks = new Set(messages.filter(m => m.role === 'assistant').map(m => m.task_id));
  const groups = new Map<string, Row[]>();
  for (const question of questions) {
    if (assistantTasks.has(question.task_id)) continue;
    const key = question.task_id || question.id;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(question);
  }
  const after = new Map<number, Row[]>();
  for (const [task, cards] of groups) {
    let anchor = -1;
    messages.forEach((m, index) => { if (m.task_id === task) anchor = index; });
    // Imported older records may have lost their task message. Use when the
    // question was asked, never its updated time (which changes on answering).
    if (anchor < 0) {
      const created = cards[0].created || '';
      messages.forEach((m, index) => { if ((m.created || '') <= created) anchor = index; });
    }
    const row = { id: `question-turn-${task}`, task_id: task, role: 'question',
      text: '', created: cards[0].created, questions: cards };
    if (!after.has(anchor)) after.set(anchor, []);
    after.get(anchor)!.push(row);
  }
  return [...(after.get(-1) || []), ...messages.flatMap((message, index) =>
    [message, ...(after.get(index) || [])])];
}
