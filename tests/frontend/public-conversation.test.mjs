import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { publicConversationLink } from '../../frontend/studio/lib/public-conversation.ts';

test('shared links resolve to exported objects instead of the original guest workspace', () => {
  assert.deepEqual(publicConversationLink('document:artifact_86b50c2eec644239962c'), { kind: 'document', id: 'artifact_86b50c2eec644239962c' });
  assert.deepEqual(publicConversationLink('source:s_43048f565c23'), { kind: 'source', id: 's_43048f565c23' });
  assert.deepEqual(publicConversationLink('/#sequence/thread_34d5afa653154a828070/file_569f0779235e4d5396f0'), { kind: 'sequence', id: 'file_569f0779235e4d5396f0' });
  assert.deepEqual(publicConversationLink('/api/studio/threads/thread_34d5afa653154a828070/files/file_569f0779235e4d5396f0/download'), { kind: 'file', id: 'file_569f0779235e4d5396f0' });
  for (const href of ['javascript:alert(1)', '//attacker.example', '/api/auth/guest', '/#thread/private', 'https://ampilotlab.com/api/auth/guest']) {
    assert.deepEqual(publicConversationLink(href), { kind: 'none' });
  }
});

test('the published conversation includes the complete chronological exchange and anchored choices', () => {
  const data = JSON.parse(fs.readFileSync(new URL('../../frontend/public/examples/cheese-film/conversation.json', import.meta.url)));
  const messages = data.turns.flatMap(t => t.messages);
  assert.equal(messages.length, 24);
  assert.equal(data.turns.length, 12);
  assert.equal(new Set(messages.map(m => m.id)).size, 24);
  assert.deepEqual(messages.map(m => m.seq), [...messages].sort((a, b) => a.seq - b.seq).map(m => m.seq));
  assert.match(messages[0].text, /^Help me design/);
  assert.match(messages.at(-1).text, /computational design is complete/);
  for (const [index, turn] of data.turns.entries()) {
    assert.equal(turn.messages[0].role, 'user');
    for (const q of turn.questions.filter(q => q.status === 'answered')) {
      assert.ok(data.turns[index + 1].messages.some(m => m.role === 'user' && m.text.trim() === q.response.trim()), q.id);
    }
  }
  assert.equal(data.turns.flatMap(t => t.questions).length, 8);
  assert.equal(data.evaluation.length, 50);
  const comparison = data.evaluation.find(row => row.candidate_id === 'AMP-e5ad37-038');
  assert.equal(comparison.length, 27);
  assert.equal(comparison.formal_charge, 5);
  assert.equal(comparison.mass_da, 3329.97786);
  const serialized = JSON.stringify(data);
  assert.doesNotMatch(serialized, /"(?:cookies|client_id|arguments|engine\.context|engine\.request)"|\/Users\//);
  assert.doesNotMatch(messages.map(m => m.text).join(' '), /[\u3400-\u9fff]/);
});

const cases = [
  ['coating-wash', 7, 14, 8, 'gpt-6.1-sol'],
  ['coating-routes', 5, 10, 4, 'claude-sonnet-5-5'],
  ['magainin-sumo', 3, 6, 0, 'gpt-6.1-sol'],
  ['nisin-lysozyme', 2, 4, 0, 'gpt-6.1-sol'],
];
for (const [id, steps, count, candidates, model] of cases) test(`public ${id} preserves the full English exchange and portable materials`, () => {
  const root = new URL(`../../frontend/public/examples/${id}/`, import.meta.url);
  const data = JSON.parse(fs.readFileSync(new URL('conversation.json', root)));
  assert.equal(data.turns.length, steps);
  const messages = data.turns.flatMap(t => t.messages);
  assert.equal(messages.length, count);
  assert.equal(data.candidates.length, candidates);
  assert.equal(new Set(messages.map(m => m.id)).size, count);
  assert.deepEqual(messages.map(m => m.seq), [...messages].sort((a,b) => a.seq-b.seq).map(m => m.seq));
  for (const [i, turn] of data.turns.entries()) {
    assert.equal(turn.model, model);
    assert.equal(turn.messages[0].role, 'user');
    assert.equal(turn.messages.at(-1).role, 'assistant');
    for (const q of turn.questions) {
      assert.equal(q.status, 'answered');
      assert.ok(data.turns[i+1].messages.some(m => m.role === 'user' && m.text.trim() === q.response.trim()));
    }
  }
  const serialized = JSON.stringify(data);
  assert.doesNotMatch(serialized, /"(?:cookies|client_id|arguments|engine\.context|engine\.request)"|\/Users\/|Bearer /);
  assert.doesNotMatch(messages.map(m => m.text).join(' '), /[\u3400-\u9fff]/);
  for (const path of serialized.matchAll(/\/public\/examples\/[\w-]+\/(?:figures\/)?[\w.-]+/g)) {
    const target = new URL('../../frontend' + path[0], import.meta.url);
    assert.ok(fs.existsSync(target), path[0]);
    assert.equal(publicConversationLink(path[0]).kind, 'external');
  }
  const report = fs.readFileSync(new URL('report.html', root), 'utf8');
  assert.doesNotMatch(report, /href=["'][^"']*(?:\/api\/|#(?:thread|source|sequence|document)\/)/);
  assert.doesNotMatch(report, /<img[^>]+src=["']https?:/);
  assert.ok(fs.statSync(new URL('design-materials.zip', root)).size > 1000);
  if (id === 'magainin-sumo') {
    assert.match(data.completion_label, /reference-based/);
    assert.match(fs.readFileSync(new URL('reference-map.html', root), 'utf8'), /does not contain an assembled/);
  }
});

test('public asset links cannot traverse directories or select an unpublished example', () => {
  for (const href of ['/public/examples/magainin-sumo/../secret.json', '/public/examples/private/report.html', '/public/examples/nisin-lysozyme/%2e%2e/report.html']) assert.deepEqual(publicConversationLink(href), { kind: 'none' });
});

test('Recent research searches the curated public examples without private thread metadata', async () => {
  const { findPublicExamples, publicExamples } = await import('../../frontend/studio/lib/public-examples.ts');
  assert.deepEqual(publicExamples.map(e => e.id), ['milk-spoilage', 'coating-wash', 'coating-routes', 'magainin-sumo', 'nisin-lysozyme', 'cheese-film']);
  assert.deepEqual(findPublicExamples('pseudomonas').map(e => e.id), ['milk-spoilage']);
  assert.deepEqual(findPublicExamples('SUMO').map(e => e.id), ['magainin-sumo']);
  assert.deepEqual(findPublicExamples('dry crackers').map(e => e.id), ['nisin-lysozyme']);
  assert.equal(findPublicExamples('unpublished private thread').length, 0);
});

test('shared workspace routes accept only explicitly published records', async () => {
  const { sharedResearchId } = await import('../../frontend/studio/lib/public-examples.ts');
  assert.equal(sharedResearchId('#shared/coating-wash?turn=turn-7'), 'coating-wash');
  for (const route of ['#shared/unpublished', '#thread/thread_630f4e7ffd004b97ace7', '#shared/coating-wash/../private', '#shared/coating-wash#secret']) assert.equal(sharedResearchId(route), '');
});

test('regenerated batches retain their own candidate files and evaluation tables', () => {
  const root = new URL('../../frontend/public/examples/coating-wash/', import.meta.url);
  const data = JSON.parse(fs.readFileSync(new URL('conversation.json', root)));
  const generation = data.turns.flatMap(t => t.outputs).filter(o => o.kind === 'generation');
  assert.equal(generation.length, 2);
  assert.notEqual(generation[0].file_id, generation[1].file_id);
  for (const [i, output] of generation.entries()) {
    const rows = data.candidate_sets[output.file_id];
    assert.equal(rows.length, 4);
    assert.ok(rows.every(r => r.candidate_id.startsWith(i === 0 ? 'AMP-87b0b3-' : 'AMP-0199f8-')));
    assert.ok(fs.existsSync(new URL('../../frontend' + data.files[output.file_id], import.meta.url)));
  }
  assert.equal(Object.keys(data.evaluations).length, 2);
  assert.ok(Object.values(data.evaluations).every(rows => rows.length === 4));
});

test('the milk-spoilage example is a complete run, with every file its conversation points at', () => {
  // The run driven end to end on 2026-12-23: twelve stages closed, seven researcher turns, a
  // saved handoff report. Published so a visitor can read the whole flow before starting
  // their own. It carries no Chinese text and no local paths, like every other example.
  const root = new URL('../../frontend/public/examples/milk-spoilage/', import.meta.url);
  const data = JSON.parse(fs.readFileSync(new URL('conversation.json', root)));
  assert.equal(data.schema, 'ampilot.public-conversation.v1');
  assert.equal(data.turns.length, 7);
  const messages = data.turns.flatMap(t => t.messages);
  assert.equal(messages.length, 14);
  assert.equal(new Set(messages.map(m => m.id)).size, 14);
  assert.deepEqual(messages.map(m => m.seq), [...messages].sort((a, b) => a.seq - b.seq).map(m => m.seq));
  for (const turn of data.turns) assert.equal(turn.messages[0].role, 'user');
  assert.match(messages[0].text, /^I want to design an antimicrobial peptide/);

  // Every answered card is followed by the researcher's own words in the next turn.
  for (const [index, turn] of data.turns.entries())
    for (const q of turn.questions.filter(q => q.status === 'answered'))
      assert.ok(data.turns[index + 1].messages.some(m => m.role === 'user' && m.text.trim() === q.response.trim()), q.id);

  assert.equal(data.evaluation.length, 16, 'the generated batch');
  assert.equal(Object.keys(data.documents).length, 1);
  assert.equal(Object.keys(data.figures).length, 2);
  for (const href of Object.values(data.files)) assert.ok(fs.existsSync(new URL('../../frontend' + href, import.meta.url)), href);
  for (const figure of Object.values(data.figures)) assert.ok(fs.existsSync(new URL('../../frontend' + figure.src, import.meta.url)), figure.src);
  for (const name of ['report.html', 'report.md', 'candidates.csv', 'design-materials.zip'])
    assert.ok(fs.existsSync(new URL(name, root)), name);

  const serialized = JSON.stringify(data);
  assert.doesNotMatch(serialized, /"(?:cookies|client_id|arguments|engine\.context|engine\.request)"|\/Users\//);
  assert.doesNotMatch(messages.map(m => m.text).join(' '), /[\u3400-\u9fff]/);
});

test('every published example offers the question that actually started it', async () => {
  const { publicExamples, openingQuestion } = await import('../../frontend/studio/lib/public-examples.ts');
  for (const example of publicExamples) {
    const data = JSON.parse(fs.readFileSync(new URL(
      `../../frontend/public/examples/${example.id}/conversation.json`, import.meta.url)));
    const first = data.turns[0].messages[0];
    assert.equal(first.role, 'user', example.id);
    // Verbatim, not a paraphrase: the visitor is told this is the example's opening, so it
    // has to be the example's opening.
    assert.equal(openingQuestion(example.id), first.text.split(/\s+/).join(' '), example.id);
    assert.ok(openingQuestion(example.id).length > 40, example.id);
  }
  assert.equal(openingQuestion('not-published'), '');
});

test('the standalone viewer carries an opening back through the route, and nothing else does', async () => {
  const { openingFromRoute, openingQuestion } = await import('../../frontend/studio/lib/public-examples.ts');
  assert.equal(openingFromRoute('#new?from=milk-spoilage'), openingQuestion('milk-spoilage'));
  for (const route of ['#new?from=unpublished', '#new', '#new?from=', '#new?from=milk-spoilage&x=1',
                       '#shared/milk-spoilage', '#new?from=../private', ''])
    assert.equal(openingFromRoute(route), '', route);
});

test('a bare click handler cannot pass its event into the composer as an opening', () => {
  // fresh() grew an `opening` parameter, and `@click="fresh"` hands a MouseEvent to the
  // first parameter of whatever it calls. That would have put [object MouseEvent] in a
  // researcher's composer every time they clicked New research.
  const app = fs.readFileSync(new URL('../../frontend/studio/components/App.vue', import.meta.url), 'utf8');
  for (const match of app.matchAll(/@click="fresh(\(\))?"/g))
    assert.equal(match[1], '()', 'a fresh handler must be called with no arguments: ' + match[0]);
  assert.ok(app.includes('@click="fresh()"'), 'the handlers are still there to guard');
  // The emitted value is a string by the component contract, so this one passes through.
  assert.ok(app.includes('@new-research="fresh"'));
});
