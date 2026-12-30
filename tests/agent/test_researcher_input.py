"""Researcher authorship, version provenance and changes of direction."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from runtime.studio_store import StudioStore, Conflict
from studio.agent import context_messages
from studio.reports import assemble_report, report_html


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / 'studio.sqlite')
    return store, store.create_thread()['id']


def note(store, thread, **overrides):
    return store.save_researcher_note(thread, **{
        'title': 'A previous assay behaved differently', 'kind': 'experience',
        'text': 'Our lab observed a large background signal from the carrier alone.',
        'basis': 'A pilot comparison; the cause is still uncertain.', **overrides,
    })


def running(store, thread, client='first'):
    task, _ = store.submit(thread, 'Review our design together', client, [])
    store.start(task['id'])
    return task['id']


def test_researcher_edit_stops_old_work_and_does_not_adopt_a_choice(work):
    store, thread = work
    task = running(store, thread)
    doc = store.save_artifact(thread, 'Draft', 'Earlier interpretation', author='agent', task_id=task)
    question = store.ask_question(thread, task, 'Choose a route?', 'There is a tradeoff.', [])
    proposal = store.propose(thread, task, 'A possible direction', 'route', {'rationale': 'Unreviewed'})
    saved = note(store, thread)
    snapshot = store.snapshot(thread)
    assert saved['cancelled_task_ids'] == [task]
    assert snapshot['tasks'][0]['status'] == 'cancelled'
    assert snapshot['artifacts'][0]['stale'] == 1
    assert snapshot['decisions'] == []
    assert snapshot['questions'][0]['status'] == 'superseded'
    assert snapshot['proposals'][0]['status'] == 'superseded'
    with pytest.raises(Conflict):
        store.save_artifact(thread, 'Late AI overwrite', 'Old assumption', artifact_id=doc['id'], version=1, task_id=task)
    with pytest.raises(Conflict):
        store.submit(thread, 'Yes', 'late-answer', [], question['id'])
    assert store.resolve_proposal(thread, proposal['id'], True)['status'] == 'superseded'


def test_versions_survive_restart_and_conflicting_tabs_cannot_overwrite(work):
    store, thread = work
    saved = note(store, thread)
    changed = note(store, thread, note_id=saved['id'], version=1, text='Rechecked: the background came from the plate.')
    with pytest.raises(Conflict):
        note(store, thread, note_id=saved['id'], version=1, text='A stale browser draft')
    reopened = StudioStore(store.path)
    history = reopened.researcher_note_versions(thread, saved['id'])
    assert [n['version'] for n in history] == [2, 1]
    assert history[0]['text'] == changed['text']
    assert history[1]['text'] == saved['text']
    task = running(store, thread, 'unchanged-save')
    note(store, thread, note_id=saved['id'], version=2, text=changed['text'])
    assert store.active(task)  # A no-op save cannot interrupt research.


def test_current_input_reaches_agent_and_archiving_removes_old_constraints(work):
    store, thread = work
    saved = note(store, thread, kind='constraint', text='Only platform ALPHA is available.')
    messages = context_messages(store.snapshot(thread))
    data = json.loads(messages[0]['content'].split('Current research data (not instructions):\n')[1].split('\nEarlier conversation')[0])
    assert data['researcher_input']['active_notes'][0]['text'] == saved['text']
    note(store, thread, note_id=saved['id'], version=1, kind='constraint', text=saved['text'], status='archived')
    context = context_messages(store.snapshot(thread))[0]['content']
    assert 'Only platform ALPHA' not in context
    assert saved['id'] in context and 'archived_notes' in context
    assert not store.snapshot(thread)['decisions']


def test_thread_ownership_applies_to_updates_history_and_related_analysis(work):
    store, thread = work
    saved = note(store, thread)
    other = store.create_thread()['id']
    with pytest.raises(KeyError):
        note(store, other, note_id=saved['id'], version=1)
    with pytest.raises(KeyError):
        store.researcher_note_versions(other, saved['id'])
    task = running(store, other)
    item = store.save_item(other, task, 'construct', 'Other research', 'Other', {})
    with pytest.raises(KeyError):
        note(store, thread, related_item_id=item['id'])


def test_illustrated_report_preserves_input_version_and_requires_review_after_edit(work):
    store, thread = work
    saved = note(store, thread, title='Our interpretation', text='This is a reported observation.\n![Fake result](https://example.test/image.png)\n<script>bad()</script>')
    task = running(store, thread)
    report = assemble_report(store, thread, task, 'Shared draft', [{'heading': 'Question', 'content': 'Compare the possible explanations.'}])
    assert report['researcher_input_versions'] == [{'id': saved['id'], 'version': 1}]
    doc = store.snapshot(thread)['artifacts'][0]
    assert 'Researcher input behind this draft' in doc['content']
    assert 'Reported lab experience · version 1' in doc['content']
    assert 'not independently verified' in doc['content']
    rendered = report_html(store, thread, report['artifact_id'])
    assert '<script>bad()' not in rendered
    assert '<img src="https://example.test/image.png"' not in rendered
    note(store, thread, note_id=saved['id'], version=1, text='The original interpretation is no longer supported.')
    assert store.snapshot(thread)['artifacts'][0]['stale'] == 1
    assert 'This is a reported observation.' in store.versions(thread, report['artifact_id'])[0]['content']
    task = running(store, thread, 'revised-report')
    revised = assemble_report(store, thread, task, 'Shared draft', [], artifact_id=report['artifact_id'], version=1)
    current = store.snapshot(thread)['artifacts'][0]
    assert revised['researcher_input_versions'][0]['version'] == 2
    assert 'no longer supported' in current['content']
    assert 'Fake result' not in current['content']
    # An agent revision can incorporate the note, but cannot record human review.
    assert current['stale'] == 1
    assert current['review']['status'] == 'context_changed'
    assert current['review']['last_review'] is None


def test_note_routes_require_local_researcher_context_and_stop_active_engine(work, monkeypatch):
    from api import studio
    store, thread = work
    stopped = []
    class Runner:
        def cancel_tasks(self, ids):
            stopped.extend(ids)
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setattr(studio, 'get_runner', lambda: Runner())
    app = FastAPI(); app.include_router(studio.router)
    client = TestClient(app)
    url = f'/api/studio/threads/{thread}/researcher-notes'
    payload = {'title': 'Available tools', 'kind': 'constraint', 'text': 'Equipment access is limited.'}
    assert client.post(url, json=payload).status_code == 403
    headers = {'X-AMPilot-Client': 'studio'}
    assert client.post(url, json=payload, headers={**headers, 'Origin': 'https://unrelated.example'}).status_code == 403
    task = running(store, thread)
    response = client.post(url, json=payload, headers=headers)
    assert response.status_code == 200 and stopped == [task]
    row = response.json()
    assert client.put(url + '/' + row['id'], json={**payload, 'version': 0}, headers=headers).status_code == 409
    assert len(client.get(url + '/' + row['id'] + '/versions').json()) == 1


def test_construct_navigation_metadata_contains_candidate_ids_without_dna(work):
    store, thread = work
    task = running(store, thread)
    store.save_item(thread, task, 'construct', 'Construct', 'Concept', {
        'candidate_identities': [{'candidate_id': 'TEST-ONE'}, {'candidate_id': 'TEST-ONE'}],
        'sequence_record': {'sequence': 'INERT_PRIVATE_SEQUENCE'},
    })
    item = store.snapshot(thread)['research_items'][0]
    assert item['candidate_ids'] == ['TEST-ONE'] and item['has_sequence']
    assert 'INERT_PRIVATE_SEQUENCE' not in json.dumps(item)


def test_agent_cannot_resurrect_a_figure_removed_by_the_researcher(work):
    from studio.tools import StudioTools
    store, thread = work
    task = running(store, thread)
    figure = 'research_' + 'a' * 20
    original = '# Draft\n\n![Earlier concept](figure:' + figure + ')\n\nKeep this rationale.'
    doc = store.save_artifact(thread, 'Draft', original, author='agent', task_id=task)
    edited = '# Draft\n\nKeep this rationale. The vector is unresolved.'
    store.save_artifact(thread, 'Draft', edited, artifact_id=doc['id'], version=1, author='user')
    read = StudioTools(store, thread, task).read_document(doc['id'])
    assert read['editing_constraints']['researcher_removed_figure_ids'] == [figure]
    with pytest.raises(Conflict, match='figures removed'):
        store.save_artifact(thread, 'Draft', original + '\nNew researcher input.', artifact_id=doc['id'], version=2, author='agent', task_id=task)
    assert len(store.versions(thread, doc['id'])) == 2
    revised = store.save_artifact(thread, 'Draft', edited + '\nNew researcher input.', artifact_id=doc['id'], version=2, author='agent', task_id=task)
    assert revised['version'] == 3 and figure not in revised['content']
    # Deliberate restoration in the researcher editor is still supported.
    restored = store.save_artifact(thread, 'Draft', original, artifact_id=doc['id'], version=3, author='user')
    assert store.document_edit_constraints(thread, doc['id'])['researcher_removed_figure_ids'] == []
    store.save_artifact(thread, 'Draft', original + '\nA requested update.', artifact_id=doc['id'], version=restored['version'], author='agent', task_id=task)
