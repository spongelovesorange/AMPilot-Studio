/** Presentation follows recorded work; poses never drive the research workflow. */
export type PilotState = 'idle' | 'thinking' | 'searching' | 'reading' | 'analyzing' | 'writing' | 'waiting' | 'complete' | 'error' | 'paused';
export type PilotPose = 'float' | 'sit' | 'peek' | 'carry' | 'fly' | 'cheer';

/** Presentation receives only focus/visibility flags, never password characters. */
export function loginPilotState(input: { submitting: boolean; failed: boolean; passwordFocused: boolean; hasPassword: boolean; passwordVisible: boolean; accountFocused: boolean; accountLength: number }) {
  const privacy: 'none' | 'cover' | 'peek' = input.submitting ? 'none' : input.passwordFocused || input.hasPassword ? input.passwordVisible ? 'peek' : 'cover' : 'none';
  return {
    privacy,
    state: (input.submitting ? 'thinking' : input.failed ? 'error' : 'idle') as PilotState,
    pose: (input.failed && privacy === 'none' ? 'peek' : 'float') as PilotPose,
    gaze: privacy === 'none' && input.accountFocused ? Math.max(-5, Math.min(5, (input.accountLength - 10) / 3)) : 0,
    caption: input.submitting ? 'Checking your boarding pass…' : privacy === 'cover' ? 'Looking away. Promise.' : privacy === 'peek' ? 'You said I could look, right?' : input.failed ? 'We can try that again.' : input.accountFocused ? 'Nice to meet the human.' : 'Helmet on. Lab coat… pending.',
  };
}
export function resolvePilotPose(state: PilotState, pose: PilotPose | 'auto' = 'auto'): PilotPose {
  if (pose !== 'auto') return pose;
  if (state === 'searching') return 'fly';
  if (state === 'complete') return 'cheer';
  if (state === 'error') return 'peek';
  return state === 'idle' ? 'float' : 'sit';
}
type Row = Record<string, any>;
export const pilotStates: { id: PilotState; label: string; detail: string; line: string }[] = [
  { id: 'idle', label: 'Ready', detail: 'A little wave. A fresh question. Your direction.', line: 'Where shall we start?' },
  { id: 'thinking', label: 'Thinking', detail: 'Molecule lights gather while AMPilot prepares a response.', line: 'Let’s think this through.' },
  { id: 'searching', label: 'Searching', detail: 'The magnifier follows an active evidence or literature search.', line: 'Looking for useful evidence.' },
  { id: 'reading', label: 'Reading', detail: 'An open book accompanies a source, file, or document being read.', line: 'Taking a closer look.' },
  { id: 'analyzing', label: 'Analyzing', detail: 'A small instrument lights up while a scientific tool is running.', line: 'Working through the details.' },
  { id: 'writing', label: 'Writing', detail: 'A pencil moves while a document is being prepared or saved.', line: 'Putting the pieces into words.' },
  { id: 'waiting', label: 'Your turn', detail: 'Pilot settles down and listens when your direction is needed.', line: 'What do you think?' },
  { id: 'complete', label: 'Response ready', detail: 'One little hop when a new response finishes. Then back to rest.', line: 'Ready for your thoughts.' },
  { id: 'error', label: 'Needs attention', detail: 'A quiet, concerned pose accompanies an interrupted attempt.', line: 'Let’s take another look.' },
  { id: 'paused', label: 'Paused', detail: 'The instruments rest when you stop or interrupt a response.', line: 'We can pick this up together.' },
];
const toolPoses: Record<string, PilotState> = {
  search_evidence: 'searching', search_papers_online: 'searching',
  create_document: 'writing', update_document: 'writing', read_source: 'reading', read_paper_full_text: 'reading', read_amp_record: 'reading', read_attachment: 'reading', read_document: 'reading', read_history: 'reading', read_research_item: 'reading',
  prepare_candidates: 'analyzing', evaluate_candidates: 'analyzing', profile_attachment_sequences: 'analyzing', inspect_models: 'analyzing', inspect_measurements: 'analyzing', review_formulation: 'analyzing', inspect_production_options: 'analyzing', preview_construct: 'analyzing',
  assemble_research_report: 'writing', save_document: 'writing', update_research_plan: 'writing',
};
export function derivePilotState(task: Row | undefined, events: Row[], questions: Row[], justCompleted = false): PilotState {
  if (!task) return 'idle';
  if (task.status === 'failed') return 'error';
  if (['cancelled', 'interrupted'].includes(task.status)) return 'paused';
  if (['queued', 'running'].includes(task.status)) {
    // A completed/failed tool no longer owns the pose. Progress prose cannot
    // masquerade as a running tool, and a previous task cannot animate this one.
    const event = [...events].reverse().find(row => row.task_id === task.id && ['tool.started', 'tool.completed', 'tool.failed', 'engine.started'].includes(row.kind));
    return event?.kind === 'tool.started' ? toolPoses[event.data?.name] || 'thinking' : 'thinking';
  }
  if (task.status === 'waiting' || questions.some(q => q.status === 'pending')) return 'waiting';
  return task.status === 'completed' && justCompleted ? 'complete' : 'idle';
}
export function isFreshCompletion(previous: Row | undefined, next: Row | undefined): boolean {
  return !!previous?.id && previous.id === next?.id && ['queued', 'running'].includes(previous.status) && next?.status === 'completed';
}
export type MotionPreference = 'full' | 'gentle' | 'off';
export function effectiveMotion(preference: string, reduced: boolean): MotionPreference {
  return reduced || preference === 'off' ? 'off' : preference === 'gentle' ? 'gentle' : 'full';
}

/** Draw from the remaining choices so a refresh always feels like a new pose. */
export function anotherPilotPose<T extends string>(choices: readonly T[], previous?: T, random = Math.random): T {
  const available = choices.filter(choice => choice !== previous);
  const pool = available.length ? available : choices;
  return pool[Math.min(pool.length - 1, Math.floor(Math.max(0, random()) * pool.length))];
}
