/** Apply the existing SSE payloads without fetching unchanged research files. */
type Row = Record<string, any>;

/** A retry can save cards without ever adding its own message to the conversation. */
export function groupUnattachedMilestones(cards: Row[], latestTask?: Row) {
  const groups = new Map<string, Row[]>();
  for (const card of cards) {
    const id = card.task_id || '';
    const group = groups.get(id);
    if (group) group.push(card);
    else groups.set(id, [card]);
  }
  return Array.from(groups, ([taskId, milestones]) => ({
    taskId, milestones,
    live: !!taskId && taskId === latestTask?.id && ['queued', 'running'].includes(latestTask.status),
  }));
}

/** A retry answers its original prompt without replacing the failed attempt. */
export function resolvedRetryParents(tasks: Row[]) {
  const byId = new Map(tasks.map(task => [task.id, task]));
  const resolved = new Set<string>();
  for (const task of tasks) {
    if (task.status !== 'completed' && task.status !== 'waiting') continue;
    let parent = byId.get(task.resumes_task_id);
    while (parent && !resolved.has(parent.id) && ['failed', 'interrupted', 'cancelled'].includes(parent.status)) {
      resolved.add(parent.id);
      parent = byId.get(parent.resumes_task_id);
    }
  }
  return resolved;
}

/** Serialize snapshots for one view, retaining one refresh after a burst of changes. */
export function createCoalescedRefresh(work: (key: string) => Promise<void>) {
  type Batch = { promise: Promise<void>; resolve: () => void; reject: (error: unknown) => void };
  type Request = { key: string; next?: Batch };
  let active: Request | undefined;
  function batch(): Batch {
    let resolve!: () => void, reject!: (error: unknown) => void;
    const promise = new Promise<void>((done, fail) => { resolve = done; reject = fail; });
    return { promise, resolve, reject };
  }
  function invalidate() { active?.next?.resolve(); active = undefined; }
  async function run(request: Request, current: Batch) {
    try { await work(request.key); current.resolve(); }
    catch (error) { if (active === request) current.reject(error); else current.resolve(); }
    finally {
      if (active === request) {
        const next = request.next;
        if (next) { request.next = undefined; void run(request, next); }
        else active = undefined;
      }
    }
  }
  return {
    refresh(key: string): Promise<void> {
      // Each caller waits only for its own batch, not for a busy research turn
      // to become idle. A completed send must leave the composer usable.
      if (active?.key === key) return (active.next ||= batch()).promise;
      invalidate();
      const request: Request = { key }, current = batch();
      active = request;
      void run(request, current);
      return current.promise;
    },
    invalidate,
  };
}

/** Reconcile from durable state when EventSource cannot reopen after an outage. */
export function createStreamRecovery(refresh: () => Promise<void>, reconnect: () => void, delay = 3000) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let active = false, epoch = 0;
  function cancel() { active = false; epoch++; clearTimeout(timer); timer = undefined; }
  async function attempt(current: number) {
    if (!active || current !== epoch) return;
    try {
      await refresh();
      if (active && current === epoch) { active = false; reconnect(); }
    } catch {
      // Keep the saved view available through an outage; only one request at a time.
      if (active && current === epoch) timer = setTimeout(() => { void attempt(current); }, delay);
    }
  }
  function start() {
    if (active) return;
    active = true;
    const current = ++epoch;
    timer = setTimeout(() => { void attempt(current); }, delay);
  }
  return { start, cancel };
}
// 'report.draft' is here because assembling a report redrafts and re-reviews without
// starting another tool: without it the activity line sat on whatever tool last started
// -- "Updating the shared research plan" -- for five minutes, and read as hung.
const traceKinds = new Set(['tool.started', 'tool.completed', 'tool.failed', 'engine.started', 'agent.commentary', 'research.progress', 'report.draft']);
const terminalKinds = new Set(['task.completed', 'task.waiting', 'task.failed', 'task.cancelled', 'task.interrupted']);
const materialKinds = new Set(['research.updated', 'researcher_note.updated', 'artifact.updated', 'document.reviewed', 'attachment.added', 'question.created', 'proposal.created', 'proposal.accepted', 'proposal.dismissed', 'proposal.rejected', 'decision.revoked', 'decision.recorded', 'measurements.imported', 'research.milestone']);

export function applyResearchEvent(current: Row, event: Row, threadId: string) {
  const ignored = { state: current, accepted: false, refresh: false, refreshList: false, trace: false };
  if (!event || event.thread_id !== threadId || !Number.isFinite(event.seq) || event.seq <= (current.cursor || 0)) return ignored;
  const state: Row = { ...current, cursor: event.seq };
  const data = event.data || {};
  let refresh = materialKinds.has(event.kind) || (event.kind === 'sources.updated' && data.count > 0);
  let refreshList = false;
  if (event.kind === 'answer.updated' && event.task_id && typeof data.text === 'string') {
    const messages = [...(current.messages || [])];
    const index = messages.findIndex(m => m.role === 'assistant' && m.task_id === event.task_id);
    const message = { ...(messages[index] || { id: `stream-${event.task_id}`, thread_id: threadId, task_id: event.task_id, role: 'assistant', attachment_ids: [], created: event.created }), text: data.text, status: data.status || 'streaming', _event_seq: event.seq };
    if (index < 0) messages.push(message); else messages[index] = message;
    state.messages = messages;
  }
  if (event.kind === 'task.queued' || event.kind === 'task.started' || terminalKinds.has(event.kind)) {
    const taskId = event.task_id || data.task_id;
    const status = event.kind === 'task.started' ? 'running' : event.kind.slice(5);
    if (taskId) {
      const tasks = [...(current.tasks || [])];
      const index = tasks.findIndex(t => t.id === taskId);
      const task: Row = { ...(tasks[index] || { id: taskId, thread_id: threadId, created: event.created }), status, error: data.error || '', updated: event.created, _event_seq: event.seq };
      if (event.kind === 'task.queued' && data.resumes_task_id) task.resumes_task_id = data.resumes_task_id;
      if (index < 0) tasks.push(task); else tasks[index] = task;
      state.tasks = tasks;
      if (terminalKinds.has(event.kind)) state.messages = (state.messages || []).map((message: Row) => message.task_id === taskId && message.role === 'assistant' ? { ...message, status, _event_seq: event.seq } : message);
    }
    // Queuing includes a user message (or a retry); final state includes durable
    // decisions/documents. These transitions merit a complete reconciliation.
    refresh = event.kind === 'task.queued' || terminalKinds.has(event.kind);
    refreshList = refresh;
  }
  return { state, accepted: true, refresh, refreshList, trace: traceKinds.has(event.kind) };
}

export function mergeResearchSnapshot(incoming: Row, current: Row) {
  if (!incoming.thread?.id || current.thread?.id !== incoming.thread.id) return incoming;
  const cursor = incoming.cursor || 0;
  const mergeRows = (key: string) => {
    const rows = [...(incoming[key] || [])];
    for (const local of current[key] || []) {
      if (!(local._event_seq > cursor)) continue;
      const index = rows.findIndex(row => key === 'messages' ? row.role === local.role && row.task_id === local.task_id : row.id === local.id);
      if (index < 0) rows.push(local);
      else rows[index] = { ...rows[index], ...local, id: rows[index].id, seq: rows[index].seq, created: rows[index].created };
    }
    return rows;
  };
  // A snapshot can omit the relationship sent with task.queued. Keep just that
  // link for the same task, without restoring the queued status or a deleted row.
  const parents = new Map<string, string>();
  for (const task of current.tasks || []) {
    if (task.id && task.resumes_task_id) parents.set(task.id, task.resumes_task_id);
  }
  const tasks = mergeRows('tasks').map(task => {
    const parent = parents.get(task.id);
    return parent && !('resumes_task_id' in task) ? { ...task, resumes_task_id: parent } : task;
  });
  return { ...incoming, cursor: Math.max(cursor, current.cursor || 0), messages: mergeRows('messages'), tasks };
}

export function mergeResearchActivity(incoming: Row[], current: Row[], snapshotCursor: number) {
  return [...new Map([...incoming, ...current.filter(row => row.seq > snapshotCursor)].filter(row => traceKinds.has(row.kind)).map(row => [row.seq, row])).values()].sort((a, b) => a.seq - b.seq).slice(-100);
}
