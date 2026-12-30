import json
import pytest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
from runtime.run_store import RunStore
from runtime.studio_store import Conflict, StudioStore
from studio.agent import StudioRunner, context_messages
from studio.files import parse_file, redacted, validate_measurements
from studio.tools import StudioTools, _plain, _source
from unittest.mock import Mock


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / 'research.sqlite')
    thread = store.create_thread()['id']
    return store, thread


def running(store, thread, text='Compare evidence only', client='request-0001'):
    task, _ = store.submit(thread, text, client, [])
    assert store.start(task['id'])
    return task['id']


def test_repeated_submission_is_atomic_across_store_instances(workspace):
    store, thread = workspace
    def send(_):
        return StudioStore(store.path).submit(thread, 'Compare evidence', 'same-request-id', [])
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(send, range(24)))
    assert sum(created for _, created in results) == 1
    snapshot = store.snapshot(thread)
    assert len(snapshot['tasks']) == len(snapshot['messages']) == 1


def test_redirection_discards_late_answer_sources_document_file_and_proposal(workspace):
    store, thread = workspace
    task = running(store, thread)
    store.answer(thread, task, 'A partial discussion')
    proposal = store.propose(thread, task, 'Possible direction', 'research_decision', {})
    next_task, _ = store.submit(thread, 'Change direction; do not choose', 'request-0002', [])
    assert not store.answer(thread, task, 'Obsolete answer')
    assert not store.emit(thread, task, 'tool.completed', {})
    for write in (
        lambda: store.save_sources(thread, [{'id':'late'}], task),
        lambda: store.save_artifact(thread, 'Late', 'late', task_id=task),
        lambda: store.add_attachment(thread, 'late.csv', '/tmp/late', {}, 'file_late', task_id=task),
        lambda: store.propose(thread, task, 'Late', 'research_decision', {}),
    ):
        with pytest.raises(Conflict):
            write()
    snapshot = store.snapshot(thread)
    assert snapshot['proposals'][0]['status'] == 'superseded'
    assert snapshot['messages'][1]['text'] == 'A partial discussion'
    assert snapshot['messages'][1]['status'] == 'cancelled'
    assert not snapshot['decisions'] and not snapshot['attachments'] and not snapshot['sources']
    assert store.active(next_task['id'])


def test_document_versions_protect_human_edits_and_restore_as_new_version(workspace):
    store, thread = workspace
    first = store.save_artifact(thread, 'Evidence note', 'Original')
    second = store.save_artifact(thread, 'Evidence note', 'Human correction', artifact_id=first['id'], version=1)
    with pytest.raises(Conflict):
        store.save_artifact(thread, 'Evidence note', 'Obsolete model edit', artifact_id=first['id'], version=1, author='agent')
    assert store.snapshot(thread)['artifacts'][0]['content'] == 'Human correction'
    restored = store.save_artifact(thread, 'Evidence note', 'Original', artifact_id=first['id'], version=second['version'])
    assert restored['version'] == 3
    assert [v['content'] for v in store.versions(thread, first['id'])] == ['Original', 'Human correction', 'Original']


def test_proposals_require_adoption_and_undo_invalidates_documents(workspace):
    store, thread = workspace
    task = running(store, thread)
    note = store.save_artifact(thread, 'Research note', 'Pending conclusion')
    proposal = store.propose(thread, task, 'A reviewable direction', 'research_decision', {'rationale':'evidence'})
    assert store.snapshot(thread)['decisions'] == []
    accepted = store.resolve_proposal(thread, proposal['id'], True)
    assert accepted['status'] == 'accepted' and not store.active(task)
    assert store.snapshot(thread)['artifacts'][0]['stale'] == 1
    store.undo_decision(thread, accepted['decision_id'])
    store.undo_decision(thread, accepted['decision_id'])
    assert store.snapshot(thread)['decisions'][0]['revoked'] == 1
    assert store.resolve_proposal(thread, proposal['id'], True)['status'] == 'accepted'
    assert len(store.snapshot(thread)['decisions']) == 1


def test_restart_preserves_partial_work_and_marks_interrupted(workspace):
    store, thread = workspace
    task = running(store, thread)
    store.answer(thread, task, 'Saved partial response')
    store.save_artifact(thread, 'Draft', 'Persisted')
    fresh = StudioStore(store.path)
    fresh.recover()
    snapshot = fresh.snapshot(thread)
    assert snapshot['tasks'][0]['status'] == 'interrupted'
    assert snapshot['messages'][-1]['text'] == 'Saved partial response'
    assert snapshot['artifacts'][0]['content'] == 'Persisted'
    assert not fresh.answer(thread, task, 'late')


def test_formulation_snapshot_trims_assessments_for_the_inline_chat_card(workspace):
    """The chat's formulation card (App.vue) renders straight from the
    snapshot, not a lazy per-item fetch, so the trimmed per-candidate
    assessment fields it needs must actually be in result['research_items'],
    not left inside the full payload nobody but read_research_item reads.
    """
    store, thread = workspace
    task = running(store, thread)
    payload = {'assessments': [
        {'candidate_id': 'AMP-x-001', 'recommendation_level': 'compatible_for_review', 'uncertainty': 'medium',
         'release_fit': 'reasonable_for_review', 'solubility_fit': 'needs_review', 'rationale_summary': 'fixture rationale'},
    ], 'sources': [{'id': 's1'}, {'id': 's2'}], 'context': {'application_context': 'wound'}}
    store.save_item(thread, task, 'formulation', 'Formulation review', '1 candidate reviewed', payload)
    item = store.snapshot(thread)['research_items'][0]
    assert item['assessments'] == [{'candidate_id': 'AMP-x-001', 'recommendation_level': 'compatible_for_review',
        'uncertainty': 'medium', 'release_fit': 'reasonable_for_review', 'solubility_fit': 'needs_review', 'rationale_summary': 'fixture rationale'}]
    assert item['source_count'] == 2
    assert item['application_context'] == 'wound'
    assert 'payload' not in item


def test_files_and_materials_are_scoped_to_research(workspace):
    store, thread = workspace
    other = store.create_thread()['id']
    store.add_attachment(thread, 'input.csv', '/tmp/not-read', {}, 'file_private')
    note = store.save_artifact(thread, 'Private', 'Private note')
    with pytest.raises(KeyError):
        store.attachment(other, 'file_private')
    with pytest.raises(KeyError):
        store.submit(other, 'Use file', 'request-0001', ['file_private'])
    with pytest.raises(KeyError):
        store.versions(other, note['id'])
    with pytest.raises(ValueError, match='read-only'):
        StudioTools(store, thread).call('save_document', {'title':'T', 'content':'C'})
    with pytest.raises(ValueError, match='Invalid tool arguments'):
        StudioTools(store, thread).call('read_source', {'shell':'whoami'})


@pytest.mark.parametrize('value,endpoint,blocked', [('0','hemolysis',False), ('0','MIC',True), ('-1','MIC',True), ('<4','MIC',False), ('1e999','MIC',True), ('NaN','MIC',True), ('','MIC',True)])
def test_measurements_preserve_qualifiers_and_reject_invalid_values(value, endpoint, blocked):
    payload = parse_file('results.csv', f'sample_id,endpoint,value,unit,condition\nQA-001,{endpoint},{value},uM,fixture condition\n'.encode())
    result = validate_measurements(payload)
    assert bool(result['blocked']) == blocked
    if value == '<4':
        assert result['rows'][0]['value'] == 4 and result['rows'][0]['qualifier'] == '<'
    json.dumps(result, allow_nan=False)


def test_measurement_import_requires_units_and_is_idempotent(workspace):
    store, thread = workspace
    payload = parse_file('results.csv', b'sample_id,endpoint,value,unit,condition\nQA-001,signal,0,AU,fixture\n')
    store.add_attachment(thread, 'results.csv', '/tmp/test', payload, 'file_results')
    rows = validate_measurements(payload)['rows']
    assert store.import_measurements(thread, 'file_results', rows) == 1
    assert store.import_measurements(thread, 'file_results', rows) == 0
    assert len(store.snapshot(thread)['measurements']) == 1
    payload['rows'][0]['unit'] = ''
    assert 'Missing unit' in validate_measurements(payload)['rows'][0]['errors']


def test_parser_rejects_ambiguous_table_and_reports_text_truncation():
    with pytest.raises(ValueError, match='duplicated'):
        parse_file('results.csv', b'id,id\n1,2')
    with pytest.raises(ValueError, match='more fields'):
        parse_file('results.csv', b'id,value\n1,2,3')
    assert parse_file('note.md', b'a'*120010)['warnings']
    with pytest.raises(ValueError, match='8 MB'):
        parse_file('note.md', b'a'*(8*1024*1024+1))


def test_sequence_redaction_in_structured_data_and_fasta(workspace):
    store, thread = workspace
    # Synthetic string is a parser fixture, not a proposed peptide.
    raw = 'ACDEFGHIKLMN'
    assert raw not in json.dumps(redacted({'canonical_sequence':raw,'excerpt':raw}))
    payload = parse_file('local.fa', b'>fixture\nacdef\nghikl\n')
    store.add_attachment(thread, 'local.fa', '/tmp/test', payload, 'file_fasta')
    result = StudioTools(store, thread).call('read_attachment', {'attachment_id':'file_fasta'})
    assert 'acdef' not in result['text'] and 'ghikl' not in result['text']


def test_datetime_evidence_provenance_is_serializable():
    class Source:
        def as_dict(self):
            return {'title':'Fixture', 'retrieved_at':datetime(2026, 9, 11, tzinfo=timezone.utc)}
    result = _source(_plain(Source()), 'formulation')
    assert result['retrieved_at'].startswith('2026-09-11')
    assert _source({'internal_id':'a', 'source_attribution':[{'source_url':'https://example.org/paper'}]}, 'amp')['url'].startswith('https://')
    json.dumps(result)


def test_long_conversation_keeps_latest_direction_and_can_retrieve_earlier_context(workspace):
    store, thread = workspace
    for n in range(30):
        task, _ = store.submit(thread, f'Context {n}', f'request-{n:04}', [])
        store.finish(thread, task['id'])
    snapshot = store.snapshot(thread)
    context = context_messages(snapshot)
    assert context[-1]['content'] == 'Context 29'
    assert 'read_history before_seq=' in context[0]['content']
    older = StudioTools(store, thread).call('read_history', {'before_seq':snapshot['messages'][6]['seq'], 'limit':6})
    assert older['messages'][0]['text'] == 'Context 0'


def test_runner_allows_tool_free_discussion_without_creating_decisions(workspace):
    store, thread = workspace
    seen = []
    class Discussion:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            seen.extend(messages)
            answer('We can compare evidence without selecting a route.', True)
    task, _ = store.submit(thread, 'Compare only; do not generate candidates.', 'request-0001', [])
    runner = StudioRunner(store, Discussion)
    try:
        runner.run(thread, task['id'])
    finally:
        runner.pool.shutdown(wait=True)
    snapshot = store.snapshot(thread)
    assert snapshot['tasks'][0]['status'] == 'completed'
    assert not snapshot['decisions'] and not snapshot['proposals'] and not snapshot['artifacts']
    assert seen[-1]['content'].startswith('Compare only')


def test_legacy_index_serializes_writes_across_instances_and_preserves_corruption(tmp_path):
    path = tmp_path / 'runs.json'
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda n: RunStore(path).upsert_run(f'run_{n}', user_goal='Fixture'), range(50)))
    assert RunStore(path).count_runs() == 50
    path.write_text('{broken')
    with pytest.raises(ValueError, match='preserved'):
        RunStore(path).upsert_run('new')
    assert path.read_text() == '{broken'


def test_studio_api_origin_ownership_idempotency_and_version_conflicts(workspace, monkeypatch, tmp_path):
    import api.studio as api
    store, thread = workspace
    runner = Mock()
    monkeypatch.setattr(api, 'get_store', lambda: store)
    monkeypatch.setattr(api, 'get_runner', lambda: runner)
    monkeypatch.setattr(api, 'runtime_root', lambda: tmp_path)
    app = FastAPI(); app.include_router(api.router)
    client = TestClient(app)
    path = '/api/studio/threads/' + thread
    assert client.post('/api/studio/threads', json={}).status_code == 403
    headers = {'x-ampilot-client':'studio'}
    assert client.post('/api/studio/threads', json={}, headers={**headers,'origin':'https://evil.example'}).status_code == 403
    assert client.get('/api/studio/projects', headers={'host':'evil.example'}).status_code == 403
    body = {'text':'Compare evidence', 'client_id':'request-0001'}
    assert client.post(path+'/messages', json=body, headers=headers).json()['created']
    assert not client.post(path+'/messages', json=body, headers=headers).json()['created']
    runner.submit.assert_called_once()
    doc = client.post(path+'/documents', json={'title':'Note','content':'Original'}, headers=headers).json()
    assert client.put(path+'/documents/'+doc['id'], json={'title':'Note','content':'Human edit','version':1}, headers=headers).status_code == 200
    assert client.put(path+'/documents/'+doc['id'], json={'title':'Note','content':'Stale','version':1}, headers=headers).status_code == 409
    payload = b'sample_id,endpoint,value,unit,condition\nQA-001,signal,0,AU,fixture\n'
    file = client.post(path+'/files', content=payload, headers={**headers,'x-file-name':'results.csv'}).json()
    assert client.post(path+'/files/'+file['id']+'/import', json={}, headers=headers).json()['imported'] == 1
    assert client.post(path+'/files/'+file['id']+'/import', json={}, headers=headers).json()['imported'] == 0
    exported = client.get(path+'/export?format=csv')
    assert 'QA-001' in exported.text and 'AU' in exported.text
    other = store.create_thread()['id']
    assert client.get('/api/studio/threads/'+other+'/files/'+file['id']+'/download').status_code == 404
    assert client.post(path+'/tools/read_source', json={'bad':'argument'}, headers=headers).status_code == 400


def test_compact_snapshot_does_not_repeat_full_files_and_activity_survives_reload(workspace):
    store, thread = workspace
    task = running(store, thread)
    store.emit(thread, task, 'tool.started', {'name':'read_attachment'})
    payload = {'format':'csv','row_count':1000,'rows':[{'id':n} for n in range(1000)]}
    store.add_attachment(thread, 'large.csv', '/tmp/fixture', payload, 'file_large')
    compact = store.snapshot(thread, compact=True)
    assert len(compact['attachments'][0]['payload']['rows']) == 30
    assert compact['attachments'][0]['payload']['row_count'] == 1000
    assert len(store.attachment(thread, 'file_large')['payload']['rows']) == 1000
    assert compact['activity'][-1]['data']['name'] == 'read_attachment'


def test_excel_uses_workbook_tab_order_not_zip_filename_order():
    import io
    import zipfile
    buffer = io.BytesIO()
    def sheet(value):
        return f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>sample_id</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>{value}</t></is></c></row></sheetData></worksheet>'
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr('xl/worksheets/sheet1.xml', sheet('second visible tab'))
        z.writestr('xl/worksheets/sheet2.xml', sheet('first visible tab'))
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Results" sheetId="2" r:id="r2"/><sheet name="Notes" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="worksheets/sheet1.xml"/><Relationship Id="r2" Target="worksheets/sheet2.xml"/></Relationships>')
    payload = parse_file('lab.xlsx', buffer.getvalue())
    assert payload['rows'][0]['sample_id'] == 'first visible tab'
    assert payload['sheet_count'] == 2


@pytest.mark.parametrize('compact', [False, True])
def test_evaluation_navigation_exposes_saved_identities_without_raw_data(tmp_path, compact):
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Inspect saved materials', 'navigation-test', [])
    store.start(task['id'])
    material = store.save_item(thread, task['id'], 'evaluation', 'Batch A', 'Saved evaluation', {
        'summary': [{'candidate_id': 'AMP-0042'}, {'candidate_id': 'AMP-0042'}, {}, {'candidate_id': 'AMP-0043'}],
        'candidates': [{'candidate_id': 'AMP-0042', 'sequence': 'PRIVATE_TEST_DATA'}],
    })
    store.finish(thread, task['id'])
    item = next(row for row in store.snapshot(thread, compact=compact)['research_items'] if row['id'] == material['id'])
    assert item['candidate_ids'] == ['AMP-0042', 'AMP-0043']
    assert 'payload' not in item
    assert 'PRIVATE_TEST_DATA' not in str(item)
    assert store.item(thread, material['id'])['payload']['candidates'][0]['sequence'] == 'PRIVATE_TEST_DATA'
