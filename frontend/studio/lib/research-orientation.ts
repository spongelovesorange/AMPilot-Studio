type Row = Record<string, any>;

/** Default pipeline metadata exists even for a greeting. Show a project rail
 * only when this conversation actually owns research work or a design question. */
export function hasResearchWork(state: Row): boolean {
  return Boolean(state.plan?.objective || state.plan?.work_items?.length
    || state.research_items?.length || state.artifacts?.length || state.deliveries?.length
    || state.measurements?.length
    || state.questions?.some((q: Row) => ['pending', 'answered'].includes(q.status))
    || state.decisions?.some((d: Row) => !d.revoked)
    || state.researcher_notes?.some((n: Row) => n.status === 'active'));
}

/** A saved note or literature report does not start a peptide design pipeline. */
export function hasDesignWorkflow(state: Row): boolean {
  const outputs = new Set(['candidates', 'generation', 'evaluation', 'formulation', 'interactive_map', 'production_order', 'experiment_plan']);
  return Boolean(state.research_items?.some((row: Row) =>
    ['generation', 'evaluation', 'formulation', 'construct', 'synthesis_order'].includes(row.kind))
    || state.plan?.required_outputs?.some((kind: string) => outputs.has(kind))
    || state.questions?.some((q: Row) => ['pending', 'answered'].includes(q.status)
      && (q.payload?.approved_deliverables || q.payload?.design_brief?.deliverables || []).some((kind: string) => outputs.has(kind))));
}

/** Navigation is derived from saved records, never from guessed scientific conclusions. */
export function researchOrientation(state: Row) {
  const notes = (state.researcher_notes || []).filter((n: Row) => n.status === 'active');
  const goals = notes.filter((n: Row) => n.title === 'Research goal').sort((a: Row, b: Row) => b.updated.localeCompare(a.updated));
  const opening = (state.messages || []).find((m: Row) => m.role === 'user');
  const goal = goals[0] ? { text: goals[0].text, label: 'Your saved goal', note: goals[0] }
    : state.plan?.objective ? { text: state.plan.objective, label: 'Working goal · AMPilot draft', note: null }
    : { text: opening?.text || '', label: 'Your opening question', note: null };
  return {
    goal, openingId: opening?.id || '',
    constraints: notes.filter((n: Row) => n.kind === 'constraint'),
    workingConstraints: state.plan?.constraints || [],
    decisions: (state.decisions || []).filter((d: Row) => !d.revoked && (!d.payload?.question_id || d.payload?.record_kind === 'scientific_choice')),
    answers: [
      ...(state.questions || []).filter((q: Row) => q.status === 'answered').map((q: Row) => ({
        id: q.id, title: q.response, question: q.title, messageId: q.payload?.source_message_id
          || (state.messages || []).find((m: Row) => m.role === 'user' && m.text === q.response)?.id,
      })),
      ...(state.discussion_replies || []).map((row: Row) => ({
        id: row.response_message_id, title: row.response, question: row.question || row.topic,
        messageId: row.response_message_id,
      })),
    ],
    deferredQuestions: state.plan?.deferred_questions || [],
    workingQuestions: state.plan?.open_questions || [],
    questions: [
      ...notes.filter((n: Row) => n.kind === 'question').map((n: Row) => ({ id: n.id, title: n.title, text: n.text, type: 'note' })),
      ...(state.questions || []).filter((q: Row) => q.status === 'pending').map((q: Row) => ({ id: q.id, title: q.title, type: 'question', messageId: (state.messages || []).find((m: Row) => m.role === 'assistant' && m.task_id === q.task_id)?.id })),
    ],
    recent: [
      ...notes.map((n: Row) => ({ ...n, type: 'note', detail: 'Your input' })),
      ...(state.artifacts || []).map((d: Row) => ({ ...d, type: 'document', detail: d.review?.label || (d.stale ? 'Needs review' : 'Draft') })),
      ...(state.research_items || []).filter((i: Row) => !['plan', 'figure'].includes(i.kind)).map((i: Row) => ({ ...i, type: 'research', detail: 'Saved analysis' })),
    ].sort((a: Row, b: Row) => (b.updated || '').localeCompare(a.updated || '')).slice(0, 4),
  };
}

export function sequenceEntries(items: Row[], files: Row[], zh = false) {
  const t = (cn: string, en: string) => zh ? cn : en;
  return [
    ...items.filter(i => i.kind === 'construct').map(i => ({
      id: i.id, title: i.title, version: i.version, updated: i.updated,
      kind: i.has_sequence ? 'map' : 'concept',
      label: i.has_sequence ? (i.sequence_role === 'backbone_reference' ? t('参考DNA', 'Reference DNA') : t('已提供DNA', 'Supplied DNA')) : t('构建体概念', 'Construct concept'),
      action: i.has_sequence ? t('打开序列图', 'Open sequence map') : t('打开构建体概念图', 'Open construct concept'),
      needsReview: i.decision_review?.status === 'needs_review',
    })),
    ...files.filter(f => f.payload?.format === 'genbank').map(f => ({
      id: f.id, title: f.name, version: null, updated: f.created,
      kind: 'file', label: t('GenBank 文件', 'GenBank file'), action: t('打开序列图', 'Open sequence map'), needsReview: false,
    })),
  ].sort((a, b) => (b.updated || '').localeCompare(a.updated || ''));
}

export function perspectiveSeed(_messageId: string, quote = '') {
  // Quotes are context from the assistant, never the researcher's own observation.
  const passage = quote.trim();
  return {
    title: '', kind: 'experience', text: '',
    basis: 'In response to AMPilot (AI-generated context, not a lab observation).' + (passage ? `\nSelected AI passage${passage.length > 780 ? ' (excerpt)' : ''}:\n${passage.slice(0, 780)}` : ''),
  };
}


/** A saved result and a model-authored work item are distinct facts. */
export function researchProgress(state: Row) {
  const plan = state.plan;
  const metadata = [...(state.research_items || [])].reverse().find((i: Row) => i.kind === 'plan');
  const latest = [...(state.tasks || [])].sort((a: Row, b: Row) => (b.created || '').localeCompare(a.created || ''))[0];
  const receipts = (state.deliveries || []).filter((d: Row) => d.task_id === latest?.id);
  const failed = receipts.filter((d: Row) => ['failed', 'pending'].includes(d.status));
  const newerResults = !!metadata && (state.artifacts || []).some((d: Row) => d.updated > metadata.updated);
  const saved = new Map<string, Row>();
  for (const d of state.deliveries || []) {
    if (['saved', 'review_required'].includes(d.status) && (state.artifacts || []).some((a: Row) => a.id === d.artifact_id)) saved.set(d.artifact_id, d);
  }
  return { plan, receipts: [...saved.values(), ...failed], failed, needsReview: newerResults,
    completed: (plan?.work_items || []).filter((i: Row) => i.status === 'completed').length,
    total: plan?.work_items?.length || 0,
    documents: state.artifacts || [],
  };
}
