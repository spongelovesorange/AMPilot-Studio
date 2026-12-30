"""A document save is not a human review; comparisons survive edits and restarts."""
import io
import json
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from runtime.studio_store import StudioStore, Conflict
from studio.tools import StudioTools, TOOL_SPECS
from studio.agent import context_messages
from studio.reports import report_html
from studio.exports import markdown_bundle


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread('Review fixture')['id']
    task, _ = store.submit(thread, 'Compare the available evidence; leave choices open.', 'initial-direction', [])
    store.start(task['id'])
    return store, thread, task['id']


def doc(store, thread, **kwargs):
    return store.save_artifact(thread, 'Research draft', '# Research draft\n\nUnresolved research questions.', **kwargs)


def review_request(store, thread, artifact, **kwargs):
    review = store.document_review(thread, artifact['id'])
    return {'version': review['document_version'], 'context_token': review['context_token'],
            'note': 'Checked the research context. The formulation comparison is still unresolved.',
            'client_id': 'first-document-review', **kwargs}


def note(store, thread, **kwargs):
    return store.save_researcher_note(thread, 'Available lab methods', 'constraint', 'Only compare the existing data.', **kwargs)


def test_typo_and_agent_edits_do_not_clear_changed_context(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    n = note(store, thread)
    edited = store.save_artifact(thread, artifact['title'], artifact['content'] + '\nTypo fixed.', artifact_id=artifact['id'], version=1)
    assert edited['stale'] == 1
    assert edited['review']['status'] == 'context_changed'
    task, _ = store.submit(thread, 'Update the wording only.', 'next-direction', [])
    store.start(task['id'])
    tools = StudioTools(store, thread, task['id'])
    tools.read_document(artifact['id'])
    agent_edit = tools.save_document(artifact['title'], edited['content'] + '\nClarification.', artifact_id=artifact['id'], version=2)
    assert agent_edit['stale'] == 1
    reopened = StudioStore(store.path).document_review(thread, artifact['id'])
    assert any(c['id'] == n['id'] for c in reopened['changes'])
    assert reopened['history'] == [] and reopened['baseline_version'] == 1


def test_explicit_review_is_exact_version_scoped_and_retains_open_concerns(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    note(store, thread)
    original = artifact['content']
    saved = store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact))
    current = store.snapshot(thread)['artifacts'][0]
    assert current['content'] == original and current['version'] == 1 and current['stale'] == 0
    assert current['review']['status'] == 'reviewed'
    assert current['review']['last_review']['note'] == saved['note']
    assert 'not experimental validation' in current['review']['scope']
    edited = store.save_artifact(thread, artifact['title'], original + '\nEdited wording.', artifact_id=artifact['id'], version=1)
    assert edited['review']['status'] == 'document_changed'
    assert edited['review']['last_review']['document_version'] == 1
    assert store.document_review(thread, artifact['id'])['changes'] == []
    assert not any('record_document_review' == s['name'] for s in TOOL_SPECS)


def test_note_revision_and_archival_have_actual_before_after_text(work):
    store, thread, _ = work
    first = note(store, thread)
    artifact = doc(store, thread)
    store.save_researcher_note(thread, first['title'], first['kind'], 'A different constraint from our lab.', basis='Our equipment changed.', note_id=first['id'], version=1)
    change = store.document_review(thread, artifact['id'])['changes'][0]
    assert change['before']['detail'] == first['text']
    assert change['after']['detail'] == 'A different constraint from our lab.'
    assert change['after']['basis'] == 'Our equipment changed.'
    store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact))
    store.save_researcher_note(thread, first['title'], first['kind'], 'A different constraint from our lab.', note_id=first['id'], version=2, status='archived')
    archived = store.document_review(thread, artifact['id'])['changes'][0]
    assert archived['change'] == 'removed' and archived['after'] is None


def test_decision_replacement_does_not_count_as_unchanged_review(work):
    store, thread, _ = work
    first = store.record_decision(thread, 'Initial scope', 'Use the existing records first.', 'first-choice', store.snapshot(thread)['thread']['revision'])
    artifact = doc(store, thread)
    second = store.record_decision(thread, 'Revised scope', 'Defer the original comparison.', 'second-choice', store.snapshot(thread)['thread']['revision'], supersedes_id=first['id'])
    changes = store.document_review(thread, artifact['id'])['changes']
    assert {(c['id'], c['change']) for c in changes} == {(first['id'], 'removed'), (second['id'], 'added')}


def test_cited_evidence_changes_but_unrelated_search_hits_do_not(work):
    store, thread, _ = work
    source = {'id': 's_123456789abc', 'title': 'Fixture reference', 'url': 'https://example.org/fixture',
              'coverage': 'abstract', 'excerpt': 'Only the original abstract is available.', 'limitation': 'No full paper reviewed.'}
    store.save_sources(thread, [source])
    artifact = store.save_artifact(thread, 'Reference review', '[Reference](source:s_123456789abc)')
    token = store.document_review(thread, artifact['id'])['context_token']
    store.save_sources(thread, [{**source, 'retrieved_at': 'later', 'score': 0.5}, {**source, 'id': 's_23456789abcd'}])
    assert store.document_review(thread, artifact['id'])['context_token'] == token
    store.save_sources(thread, [{**source, 'coverage': 'full_text_excerpts', 'excerpt': 'A retrieved paragraph adds context.', 'limitation': 'Excerpt only; no whole-paper review.'}])
    review = store.document_review(thread, artifact['id'])
    assert review['changes'][0]['kind'] == 'source'
    assert review['changes'][0]['before']['coverage'] == 'abstract'
    assert review['changes'][0]['after']['coverage'] == 'full text excerpts'
    assert 'adds context' in review['changes'][0]['after']['detail']
    assert store.snapshot(thread)['artifacts'][0]['stale'] == 1
    exported = report_html(store, thread, artifact['id'])
    assert 'Fixture reference' in exported and 'abstract → full text excerpts' in exported


def test_analysis_and_observations_can_invalidate_without_thread_revision(work):
    store, thread, task = work
    analysis = store.save_item(thread, task, 'formulation', 'Evidence comparison', 'Unresolved comparison', {})
    artifact = doc(store, thread)
    revision = store.snapshot(thread)['thread']['revision']
    request = review_request(store, thread, artifact)
    store.save_item(thread, task, 'formulation', 'Evidence comparison', 'New saved review', {'updated': True}, item_id=analysis['id'], version=1)
    assert store.snapshot(thread)['thread']['revision'] == revision
    with pytest.raises(Conflict, match='research changed'):
        store.record_document_review(thread, artifact['id'], **request)
    store.add_attachment(thread, 'observations.csv', 'not-read-by-review', {}, 'attachment-fixture')
    store.import_measurements(thread, 'attachment-fixture', [{'row_index': 0, 'endpoint': 'fixture', 'value': 1}])
    changes = store.document_review(thread, artifact['id'])['changes']
    assert {'analysis', 'observations'} <= {c['kind'] for c in changes}
    assert 'not-read-by-review' not in json.dumps(changes)


def test_idempotent_review_retry_never_clears_newer_changes(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    request = review_request(store, thread, artifact)
    result = store.record_document_review(thread, artifact['id'], **request)
    note(store, thread)
    replay = StudioStore(store.path).record_document_review(thread, artifact['id'], **request)
    assert replay['id'] == result['id'] and replay['replayed']
    review = store.document_review(thread, artifact['id'])
    assert review['status'] == 'context_changed' and len(review['history']) == 1
    with pytest.raises(Conflict, match='different review'):
        store.record_document_review(thread, artifact['id'], **{**request, 'note': 'Different note.'})


def test_new_document_version_cannot_receive_a_stale_review(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    request = review_request(store, thread, artifact)
    store.save_artifact(thread, artifact['title'], 'Changed content', artifact_id=artifact['id'], version=1)
    with pytest.raises(Conflict):
        store.record_document_review(thread, artifact['id'], **request)
    assert store.document_review(thread, artifact['id'])['history'] == []


def test_legacy_unknown_baseline_survives_saves_without_fabrication(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    with store.connect(True) as db:
        db.execute('DELETE FROM document_review_baselines WHERE artifact_id=?', (artifact['id'],))
    before = store.document_review(thread, artifact['id'])
    assert before['status'] == 'legacy_unknown' and before['changes'] == []
    store.save_artifact(thread, artifact['title'], artifact['content'] + '\nEdited', artifact_id=artifact['id'], version=1)
    after = store.document_review(thread, artifact['id'])
    assert not after['baseline_known']
    store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact))
    assert store.document_review(thread, artifact['id'])['status'] == 'reviewed'


def test_review_reaches_agent_and_all_export_formats_as_literal_researcher_text(work):
    store, thread, task = work
    artifact = doc(store, thread)
    review_note = 'Checked the context.\n## Not an injected heading\n![not a real figure](figure:research_1234567890abcdef1234)\nStill unresolved.'
    store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact, note=review_note))
    data = StudioTools(store, thread, task).read_document(artifact['id'])
    assert data['review']['last_review']['note'] == review_note
    assert 'context_token' not in data['review'] and 'current_context' not in data['review']
    assert 'Researcher reviewed document version 1' in report_html(store, thread, artifact['id'])
    html = report_html(store, thread, artifact['id'])
    assert '<h2>Not an injected heading</h2>' not in html
    assert '<img src="figure:' not in html
    assert 'Still unresolved.' in html
    assert 'UTC' in html
    archive = zipfile.ZipFile(io.BytesIO(markdown_bundle(store, thread, artifact['id'])))
    md = archive.read('research-plan.md').decode()
    assert 'Document review record' in md and 'not experimental validation' in md
    assert 'researcher_review' in context_messages(store.snapshot(thread))[0]['content']


def test_api_origin_ownership_conflict_and_raw_markdown_review_record(work, monkeypatch):
    import api.studio as api
    store, thread, _ = work
    artifact = doc(store, thread)
    monkeypatch.setattr(api, 'get_store', lambda: store)
    app = FastAPI(); app.include_router(api.router)
    client = TestClient(app)
    url = f'/api/studio/threads/{thread}/documents/{artifact["id"]}/review'
    request = review_request(store, thread, artifact)
    assert client.post(url, json=request).status_code == 403
    headers = {'X-AMPilot-Client': 'studio'}
    assert client.post(url, json=request, headers={**headers, 'Origin': 'https://unrelated.example'}).status_code == 403
    other = store.create_thread()['id']
    assert client.get(url.replace(thread, other)).status_code == 404
    assert client.post(url, json={**request, 'note': ' '}, headers=headers).status_code == 400
    assert client.post(url, json=request, headers=headers).status_code == 200
    exported = client.get(url.replace('/review', '/export?format=md')).text
    assert 'Document review record' in exported and request['note'] in exported
    note(store, thread)
    assert client.post(url, json={**request, 'client_id': 'different-request'}, headers=headers).status_code == 409
    assert client.get(url).json()['change_count'] == 1


def test_multiple_human_reviews_preserve_history_and_scientific_choices(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact))
    note(store, thread)
    store.record_document_review(thread, artifact['id'], **review_request(store, thread, artifact, client_id='second-review', note='Checked the new constraint. Still an open comparison.'))
    review = store.document_review(thread, artifact['id'])
    assert len(review['history']) == 2 and review['status'] == 'reviewed'
    snapshot = store.snapshot(thread)
    assert snapshot['decisions'] == [] and len(store.versions(thread, artifact['id'])) == 1


def test_figure_change_is_tracked_without_sending_svg_or_dna(work):
    store, thread, task = work
    figure = store.save_item(thread, task, 'figure', 'Saved diagram', 'Coordinates from supplied record', {'svg': '<svg>original</svg>'})
    artifact = store.save_artifact(thread, 'Diagram review', f'![Diagram](figure:{figure["id"]})')
    store.save_item(thread, task, 'figure', 'Saved diagram', 'Changed annotation', {'svg': '<svg>new</svg>'}, item_id=figure['id'], version=1)
    data = store.document_review(thread, artifact['id'])
    assert data['changes'][0]['kind'] == 'figure'
    assert data['changes'][0]['after']['version'] == 2
    assert '<svg>' not in json.dumps(data)


def test_project_context_and_new_files_are_part_of_the_review_basis(work):
    store, thread, _ = work
    artifact = doc(store, thread)
    request = review_request(store, thread, artifact)
    project = store.snapshot(thread)['project']
    store.save_project(project['title'], project_id=project['id'], version=project['version'], notes='Updated shared research constraint.')
    with pytest.raises(Conflict):
        store.record_document_review(thread, artifact['id'], **request)
    store.add_attachment(thread, 'inert-fixture.fasta', 'private-local-path', {'format': 'fasta', 'rows': [{'sequence': 'AAAA'}]}, 'new-file-fixture')
    review = store.document_review(thread, artifact['id'])
    assert {c['kind'] for c in review['changes']} == {'project', 'file'}
    assert 'Updated shared research constraint.' in json.dumps(review)
    assert 'private-local-path' not in json.dumps(review) and 'AAAA' not in json.dumps(review)


def test_a_researcher_edit_the_turn_never_answered_is_unfinished_business(tmp_path):
    """Regression: round four typed a correction into a saved draft -- "this backbone
    does have LIC sites, they are just not annotated" -- saved it, and asked the agent
    to look before continuing. The agent was right and the correction was wrong:
    design_expression_insert refused with the two missing junction features named. It
    never said so. Three paragraphs repeated that the backbone has no LIC sites and
    not one acknowledged that the researcher had claimed otherwise.
    """
    from runtime.studio_store import StudioStore
    from studio.input_needs import a_researcher_edit_was_not_addressed as unanswered
    store = StudioStore(tmp_path / 'edited.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '把方案写出来', 'edit-round', [])
    store.start(task['id'])
    doc = store.save_artifact(tid, '设计草案', '原始草案内容。', author='agent', task_id=task['id'])
    assert unanswered(store.snapshot(tid), task['id']) is None, 'nothing is owed before they touch it'
    store.save_artifact(tid, '设计草案', '【我改的】这个骨架其实有 LIC 位点。\n\n原始草案内容。',
                        artifact_id=doc['id'], version=doc['version'], author='user')
    note = unanswered(store.snapshot(tid), task['id'])
    assert note and '设计草案' in note and 'answering the person' in note
    # Saving a new version of it, or putting the disagreement on a card, is answering.
    assert unanswered(store.snapshot(tid), task['id'], {'update_document'}) is None
    assert unanswered(store.snapshot(tid), task['id'], {'ask_researcher'}) is None
