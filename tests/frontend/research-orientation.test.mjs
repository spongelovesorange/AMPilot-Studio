import test from 'node:test';
import assert from 'node:assert/strict';
import { hasResearchWork, researchOrientation, sequenceEntries, perspectiveSeed, researchProgress } from '../../frontend/studio/lib/research-orientation.ts';

test('a greeting or explanation with default pipeline metadata is ordinary chat', () => {
  assert.equal(hasResearchWork({ messages: [{ role: 'user', text: 'What can AMPilot do?' }],
    pipeline: [{ key: 'scope', done: false }], next_step: { name: 'Scope and target' },
    plan: {}, research_items: [], questions: [], sources: [{ id: 'a-read-only-lookup' }] }), false);
});

test('real research questions and saved work keep the overview available', () => {
  assert.equal(hasResearchWork({ questions: [{ status: 'pending' }] }), true);
  assert.equal(hasResearchWork({ research_items: [{ kind: 'evaluation' }] }), true);
  assert.equal(hasResearchWork({ plan: { objective: 'Design a packaging film' } }), true);
  assert.equal(hasResearchWork({ questions: [{ status: 'superseded' }], decisions: [{ revoked: 1 }] }), false);
});

test('an overview separates proposed constraints from saved human choices', () => {
  const view = researchOrientation({ plan: { objective: 'Agent working goal', constraints: ['Proposed limit'] },
    decisions: [{ id: 'old', revoked: 1 }, { id: 'active', revoked: 0 }],
    researcher_notes: [{ id: 'n', title: 'Equipment', kind: 'constraint', text: 'My limit', status: 'active', updated: '2026-09-13' }],
    questions: [{ id: 'answered', status: 'answered' }, { id: 'pending', title: 'Which context?', status: 'pending', task_id: 't' }],
    messages: [{ id: 'a', role: 'assistant', task_id: 't' }],
  });
  assert.equal(view.goal.label, 'Working goal · AMPilot draft');
  assert.deepEqual(view.workingConstraints, ['Proposed limit']);
  assert.equal(view.constraints[0].text, 'My limit');
  assert.deepEqual(view.decisions.map(d => d.id), ['active']);
  assert.deepEqual(view.questions.map(q => q.id), ['pending']);
  assert.equal(view.questions[0].messageId, 'a');
});

test('the current saved goal takes precedence, archived input never becomes current', () => {
  const view = researchOrientation({ plan: { objective: 'Outdated AI goal' }, researcher_notes: [
    { id: 'newer', title: 'Research goal', text: 'Archived goal', status: 'archived', updated: '2026-09-14' },
    { id: 'current', title: 'Research goal', text: 'Only compare evidence', status: 'active', updated: '2026-09-13' },
  ] });
  assert.equal(view.goal.text, 'Only compare evidence');
  assert.equal(view.goal.note.id, 'current');
  assert.equal(view.goal.label, 'Your saved goal');
});

test('without a plan, show the actual opening question rather than an invented summary', () => {
  const view = researchOrientation({ messages: [{ id: 'a', role: 'assistant', text: 'A proposed plan' }, { id: 'u', role: 'user', text: 'What is missing?' }] });
  assert.equal(view.goal.text, 'What is missing?');
  assert.equal(view.openingId, 'u');
  assert.deepEqual(view.questions, []);
});

test('map navigation distinguishes real DNA, reference DNA and sequence-free concepts', () => {
  const items = sequenceEntries([
    { id: 'c', kind: 'construct', has_sequence: false, title: 'Concept', updated: '2026-09-13' },
    { id: 'r', kind: 'construct', has_sequence: true, sequence_role: 'backbone_reference', title: 'Reference', updated: '2026-09-12' },
    { id: 'p', kind: 'figure', title: 'A circular-looking figure' },
  ], [{ id: 'f', name: 'DNA.gb', payload: { format: 'genbank' } }, { id: 'aa', name: 'peptides.fa', payload: { format: 'fasta' } }]);
  assert.deepEqual(items.map(i => i.id), ['c', 'r', 'f']);
  assert.equal(items[0].action, 'Open construct concept');
  assert.equal(items[1].label, 'Reference DNA');
  assert.equal(items[2].action, 'Open sequence map');
});

test('selected AI prose is quoted as context and cannot fill the human observation', () => {
  const seed = perspectiveSeed('a', 'X'.repeat(3000));
  assert.equal(seed.text, '');
  assert.match(seed.basis, /AI-generated context, not a lab observation/);
  assert.match(seed.basis, /\(excerpt\)/);
  assert.ok(seed.basis.length <= 1000);
});


test('legacy operational answers stay visible without becoming scientific choices', () => {
  const view = researchOrientation({decisions: [
    {id:'legacy',revoked:0,payload:{question_id:'q',answer:'Give a quote'}},
    {id:'chosen',revoked:0,payload:{question_id:'d',record_kind:'scientific_choice'}},
  ], questions:[{id:'q',status:'answered',response:'Give a quote',title:'Which quote?',payload:{source_message_id:'u'}}]});
  assert.deepEqual(view.decisions.map(d=>d.id), ['chosen']);
  assert.equal(view.answers[0].messageId, 'u');
});

test('saved results newer than plan and failed delivery cannot imply completion', () => {
  const p = researchProgress({plan:{work_items:[{status:'completed'}]},research_items:[{kind:'plan',updated:'2026-09-14'}],artifacts:[{id:'doc',updated:'2026-09-15'}],tasks:[{id:'now',created:'2026-09-19'}],deliveries:[{task_id:'now',status:'failed',title:'Unsaved draft'}]});
  assert.equal(p.needsReview,true);
  assert.equal(p.failed.length,1);
  assert.equal(p.documents.length,1);
});


test('saved document links remain available after a later planning-only turn', () => {
  const p = researchProgress({ tasks:[{id:'later',created:'2026-09-19'}], artifacts:[{id:'doc'}], deliveries:[
    {task_id:'earlier',status:'saved',artifact_id:'doc',version:1},
    {task_id:'update',status:'saved',artifact_id:'doc',version:2},
    {task_id:'earlier',status:'failed',title:'Old failure'},
  ]});
  assert.equal(p.failed.length,0);
  assert.equal(p.receipts.length,1);
  assert.equal(p.receipts[0].version,2);
});

test('a saved note or conceptual report does not imply a peptide design workflow', async () => {
  const { hasDesignWorkflow } = await import('../../frontend/studio/lib/research-orientation.ts');
  assert.equal(hasDesignWorkflow({ artifacts: [{ id: 'report' }], plan: { required_outputs: ['illustrated_report'] },
    pipeline: [{ key: 'handoff', done: true }], questions: [{ status: 'answered', payload: { design_brief: { deliverables: ['illustrated_report'] } } }] }), false);
  for (const kind of ['generation', 'evaluation', 'formulation', 'construct']) {
    assert.equal(hasDesignWorkflow({ research_items: [{ kind }] }), true);
  }
  assert.equal(hasDesignWorkflow({ plan: { required_outputs: ['evaluation'] } }), true);
  assert.equal(hasDesignWorkflow({ questions: [{ status: 'pending', payload: { design_brief: { deliverables: ['candidates'] } } }] }), true);
  assert.equal(hasDesignWorkflow({ questions: [{ status: 'answered', payload: { approved_deliverables: [], design_brief: { deliverables: ['candidates'] } } }] }), false);
  assert.equal(hasDesignWorkflow({ questions: [{ status: 'superseded', payload: { design_brief: { deliverables: ['candidates'] } } }] }), false);
});

test('conversation card answers link to their actual replies without creating decisions', () => {
  const view = researchOrientation({
    messages: [{ id: 'older', role: 'user', text: 'Sans' }],
    discussion_replies: [{ topic: 'Typeface', response: 'Sans', response_message_id: 'newer' }],
  });
  assert.deepEqual(view.answers, [{ id: 'newer', title: 'Sans', question: 'Typeface', messageId: 'newer' }]);
  assert.deepEqual(view.decisions, []);
});
