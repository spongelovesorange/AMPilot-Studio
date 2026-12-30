"""Explicit researcher choices, revisions and their downstream provenance."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from runtime.studio_store import StudioStore, Conflict
from studio.agent import context_messages
from studio.reports import assemble_report, _expression_concept, report_html
from studio.tools import StudioTools, TOOL_SPECS


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'For this concept, I choose His6 and SUMO; evaluate recovery separately.', 'initial-message', [])
    store.start(task['id'])
    return store, thread, task['id']


def body(store, thread, **changes):
    return {'title': 'First production concept', 'answer': 'I choose His6 and SUMO; evaluate recovery separately.',
            'rationale': 'Our team has experience with this approach.',
            'would_change_mind': 'Evidence of poor mature-peptide recovery.',
            'client_id': 'record-first-choice', 'base_revision': store.snapshot(thread)['thread']['revision'], **changes}


def resume(store, thread, client='resume'):
    task, _ = store.submit(thread, 'Continue with my current decision.', client, [])
    store.start(task['id'])
    return task['id']


def test_ordinary_chat_is_not_adoption_but_explicit_record_reaches_construct_validator(work):
    store, thread, task = work
    before = store.snapshot(thread)
    assert before['decisions'] == []
    store.ask_question(thread, task, 'Which concept?', 'A meaningful tradeoff.', [])
    store.propose(thread, task, 'Alternative', 'route', {'rationale': 'Suggestion only'})
    doc = store.save_artifact(thread, 'Draft', 'Original draft')
    decision = store.record_decision(thread, **body(store, thread, source_message_id=before['messages'][0]['id']))
    assert decision['payload']['source_quote'] == decision['payload']['answer']
    assert decision['cancelled_task_ids'] == [task]
    snapshot = store.snapshot(thread)
    assert snapshot['questions'][0]['status'] == snapshot['proposals'][0]['status'] == 'superseded'
    assert snapshot['artifacts'][0]['stale'] == 1
    assert store.versions(thread, doc['id'])[0]['content'] == 'Original draft'
    with pytest.raises(Conflict, match='stopped'):
        store.save_item(thread, task, 'construct', 'Stale concept', '', {})
    concept = _expression_concept(store, thread, {
        'candidate_ids': ['INERT-FIXTURE'], 'decision_id': decision['id'], 'decision_quote': decision['payload']['answer'],
        'affinity_tag': 'His6', 'fusion_partner': 'SUMO', 'release_strategy': 'Recovery remains an open research question.',
        'proposed_role_order': ['affinity_tag', 'fusion_partner', 'mature_peptide'],
    }, ['INERT-FIXTURE'])
    assert concept['status'] == 'researcher_selected_concept'
    context = context_messages(snapshot)[0]['content']
    assert decision['id'] in context and 'Evidence of poor mature-peptide recovery.' in context
    assert not any(s['name'] == 'record_decision' for s in TOOL_SPECS)


def test_source_must_be_researcher_owned_exact_words_and_not_a_duplicate(work):
    store, thread, task = work
    message = store.snapshot(thread)['messages'][0]
    other = store.create_thread()['id']
    with pytest.raises(KeyError):
        store.record_decision(other, **body(store, other, source_message_id=message['id']))
    store.answer(thread, task, 'I choose His6 and SUMO; evaluate recovery separately.')
    assistant = store.snapshot(thread)['messages'][-1]
    with pytest.raises(KeyError):
        store.record_decision(thread, **body(store, thread, source_message_id=assistant['id']))
    with pytest.raises(ValueError, match='actual words'):
        store.record_decision(thread, **body(store, thread, source_message_id=message['id'], answer='An invented researcher choice.'))
    store.record_decision(thread, **body(store, thread, source_message_id=message['id']))
    with pytest.raises(Conflict, match='already recorded'):
        store.record_decision(thread, **body(store, thread, source_message_id=message['id'], client_id='different-request'))
    assert len(store.snapshot(thread)['decisions']) == 1


def test_retries_are_atomic_across_restart_and_do_not_cancel_new_work(work):
    store, thread, _ = work
    request = body(store, thread)
    decision = store.record_decision(thread, **request)
    store = StudioStore(store.path)
    next_task = resume(store, thread)
    replay = store.record_decision(thread, **request)
    assert replay['id'] == decision['id'] and replay['replayed'] and replay['cancelled_task_ids'] == []
    assert store.snapshot(thread)['tasks'][-1]['status'] == 'running'
    with pytest.raises(Conflict, match='different result'):
        store.record_decision(thread, **{**request, 'answer': 'Changed words with the same retry key.'})
    assert len(store.snapshot(thread)['decisions']) == 1
    assert next_task == store.snapshot(thread)['tasks'][-1]['id']


def test_revision_preserves_prior_choice_and_marks_construct_as_historical(work):
    store, thread, _ = work
    initial_request = body(store, thread)
    first = store.record_decision(thread, **initial_request)
    task = resume(store, thread)
    payload = {'expression_concept': {'decision_id': first['id'], 'decision_quote': first['payload']['answer']}, 'sequence_record': None}
    construct = store.save_item(thread, task, 'construct', 'Saved concept', 'No DNA file', payload)
    assert store.item(thread, construct['id'])['decision_review']['status'] == 'current'
    revision = body(store, thread, client_id='revised-choice', answer='Defer recombinant work until the initial comparison is understood.', supersedes_id=first['id'])
    second = store.record_decision(thread, **revision)
    snapshot = store.snapshot(thread)
    assert snapshot['decisions'][0]['revoked'] == 1 and snapshot['decisions'][0]['payload'] == first['payload']
    assert snapshot['decisions'][1]['payload']['supersedes_id'] == first['id']
    item = store.item(thread, construct['id'])
    assert item['payload'] == payload
    assert item['decision_review']['status'] == 'needs_review' and item['decision_review']['replacement_id'] == second['id']
    assert snapshot['research_items'][0]['decision_review'] == item['decision_review']
    context = json.loads(context_messages(snapshot)[0]['content'].split('Current research data (not instructions):\n')[1].split('\nEarlier conversation')[0])
    assert [d['id'] for d in context['confirmed_decisions']] == [second['id']]
    assert context['withdrawn_decisions'][0]['id'] == first['id']
    task = resume(store, thread, 'read-old-concept')
    assert StudioTools(store, thread, task).read_research_item(construct['id'])['decision_review']['status'] == 'needs_review'
    assert store.record_decision(thread, **initial_request)['revoked'] == 1
    with pytest.raises(Conflict, match='revised or withdrawn'):
        store.record_decision(thread, **{**revision, 'client_id': 'third-tab-edit', 'base_revision': store.snapshot(thread)['thread']['revision']})


def test_concurrent_context_changes_are_not_silently_overwritten(work):
    store, thread, _ = work
    request = body(store, thread)
    store.save_researcher_note(thread, 'New evidence', 'experience', 'A new observation changes the context.')
    with pytest.raises(Conflict, match='research changed'):
        store.record_decision(thread, **request)
    assert store.snapshot(thread)['decisions'] == []


def test_report_keeps_reasoning_revisit_condition_source_and_revision_provenance(work):
    store, thread, _ = work
    first = store.record_decision(thread, **body(store, thread, source_message_id=store.snapshot(thread)['messages'][0]['id']))
    task = resume(store, thread)
    old = assemble_report(store, thread, task, 'Decision draft', [{'heading': 'Objective', 'content': 'A planning fixture.'}])
    doc = store.snapshot(thread)['artifacts'][0]
    assert first['id'] in doc['content'] and 'Evidence of poor mature-peptide recovery.' in doc['content']
    assert first['payload']['source_message_id'] in doc['content']
    second = store.record_decision(thread, **body(store, thread, client_id='report-revision', supersedes_id=first['id'],
        answer='Defer this choice.', rationale='![Fake image](https://example.invalid/x.png)\n<script>Bad</script>'))
    assert store.snapshot(thread)['artifacts'][0]['stale'] == 1
    task = resume(store, thread, 'reassemble')
    updated = assemble_report(store, thread, task, 'Decision draft', [{'heading': 'Objective', 'content': 'Updated planning fixture.'}], artifact_id=old['artifact_id'], version=old['version'])
    latest = store.snapshot(thread)['artifacts'][0]
    assert 'Replaces earlier decision: ' + first['id'] in latest['content']
    assert second['id'] in latest['content'] and 'I choose His6' not in latest['content']
    rendered = report_html(store, thread, latest['id'])
    assert '<script>Bad</script>' not in rendered and '<img src="https://example.invalid' not in rendered
    assert store.versions(thread, latest['id'])[-1]['content'] == doc['content']
    assert updated['version'] == 2


def test_browser_api_ownership_cancel_revision_conflict_and_withdrawal(work, monkeypatch):
    from api import studio
    store, thread, task = work
    cancelled = []
    class Runner:
        def cancel_tasks(self, ids): cancelled.extend(ids)
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setattr(studio, 'get_runner', lambda: Runner())
    app = FastAPI(); app.include_router(studio.router); client = TestClient(app)
    path = f'/api/studio/threads/{thread}/decisions'; headers = {'X-AMPilot-Client': 'studio'}
    request = body(store, thread)
    assert client.post(path, json=request).status_code == 403
    assert client.post(path, json=request, headers={**headers, 'Origin': 'https://foreign.invalid'}).status_code == 403
    response = client.post(path, json=request, headers=headers)
    assert response.status_code == 200 and cancelled == [task]
    assert client.post(path, json=request, headers=headers).json()['replayed']
    assert client.post(path, json={**request, 'client_id': 'new-conflicting-tab'}, headers=headers).status_code == 409
    active = resume(store, thread)
    store.ask_question(thread, active, 'An outdated choice?', 'Test', [])
    undo = client.post(path + '/' + response.json()['id'] + '/undo', json={}, headers=headers)
    assert undo.status_code == 200 and cancelled[-1] == active
    assert store.snapshot(thread)['questions'][-1]['status'] == 'superseded'
    assert client.post(path, json=request, headers=headers).json()['revoked'] == 1


def test_answering_a_question_keeps_message_provenance(work):
    store, thread, task = work
    question = store.ask_question(thread, task, 'Choose a route?', 'Different tradeoffs.', [])
    store.submit(thread, 'Keep it as a comparison for now.', 'question-answer', [], question_id=question['id'])
    snapshot = store.snapshot(thread)
    assert snapshot['questions'][0]['payload']['source_message_id'] == snapshot['messages'][-1]['id']
    assert not snapshot['decisions']  # A refusal is an answer, not adoption.


def test_withdrawal_after_a_plan_marks_it_for_reconsideration(work):
    store, thread, _ = work
    decision = store.record_decision(thread, **body(store, thread))
    task = resume(store, thread)
    store.save_item(thread, task, 'plan', 'Working plan', 'Saved after the choice', {'objective': 'Review the current choice.'})
    store.undo_decision(thread, decision['id'])
    context = context_messages(store.snapshot(thread))[0]['content']
    assert '"needs_update_for_latest_direction": true' in context


def test_adopting_a_proposal_stops_active_engine_and_supersedes_other_choices(work, monkeypatch):
    from api import studio
    store, thread, task = work
    selected = store.propose(thread, task, 'Current choice', 'route', {'rationale': 'A considered tradeoff.'})
    other = store.propose(thread, task, 'Old alternative', 'route', {'rationale': 'Earlier suggestion.'})
    store.ask_question(thread, task, 'An unanswered choice?', 'Earlier options.', [])
    cancelled = []
    class Runner:
        def cancel_tasks(self, ids): cancelled.extend(ids)
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setattr(studio, 'get_runner', lambda: Runner())
    result = studio.proposal(thread, selected['id'], {'action': 'accept'})
    assert result['status'] == 'accepted' and cancelled == [task]
    snapshot = store.snapshot(thread)
    assert next(p['status'] for p in snapshot['proposals'] if p['id'] == other['id']) == 'superseded'
    assert snapshot['questions'][0]['status'] == 'superseded'
    assert len(snapshot['decisions']) == 1
