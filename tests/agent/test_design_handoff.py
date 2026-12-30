"""Regression of the surface-coating case: imports, maps and report recovery."""
import hashlib
import io
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.reports import report_html
from studio.document_updates import save_research_document, merge_text
from studio.references import import_reference, search_references, RESOURCES
from studio.sequence_embed import packet_for_target, map_fragment, script_hash
from studio.exports import markdown_bundle


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'View the original reference and save a report. Do not insert an AMP.', 'case-start', [])
    store.start(task['id'])
    return store, thread, task['id'], StudioTools(store, thread, task['id'])


def test_search_references_marks_which_backbones_the_design_tool_actually_supports(work, monkeypatch):
    store, thread, task, tools = work
    monkeypatch.setenv('AMPILOT_REFERENCE_ONLINE', '0')
    result = tools.call('search_sequence_references', {'query': '1S'})
    row = next(r for r in result['records'] if r['name'] == '1S')
    assert row['compatible_with_design_expression_insert'] is True
    assert result['lic_v1_compatible_catalog_count'] == 82
    puc19 = tools.call('search_sequence_references', {'query': 'puc19'})
    assert puc19['records'][0]['compatible_with_design_expression_insert'] is False


def test_a_csv_in_sequence_attachment_ids_is_dropped_on_the_receipt_not_refused(work):
    """Regression: a real session had the model put a candidate-sequence CSV
    (not a GenBank map) into sequence_attachment_ids. First the error named
    neither the bad id nor its format; then naming them still cost a re-send of
    the whole finished report. A CSV cannot be drawn as a map either way, so the
    report saves without it and the receipt names the file and what it is.
    """
    store, thread, task, tools = work
    from studio.files import parse_file
    raw = b'candidate_id,sequence\nAMP-x-001,ACDEFGHIK\n'
    path = store.path.parent / 'candidates.csv'
    path.write_bytes(raw)
    store.add_attachment(thread, 'candidates.csv', str(path), parse_file('candidates.csv', raw), 'file_csv')
    doc = tools.call('assemble_research_report', {'title': 'T', 'sections': [{'heading': 'H', 'content': 'C'}], 'sequence_attachment_ids': ['file_csv']})
    assert doc['artifact_id']
    repair = ' '.join(doc['auto_repaired'])
    assert 'file_csv' in repair and 'csv' in repair and 'GenBank' in repair
    assert 'sequence-embed' not in report_html(store, thread, doc['artifact_id'])
    # And the delivery receipt records what was embedded, not what was asked for: it
    # went on saying "参考地图本身不代表已插入 AMP" about a map the report never drew.
    receipt = [d for d in store.snapshot(thread)['deliveries'] if d['status'] == 'saved'][-1]
    assert 'sequence_attachment_ids' not in receipt['linked_outputs']


def test_case_reference_to_report_without_decision_quote(work, monkeypatch):
    store, thread, task, tools = work
    monkeypatch.setenv('AMPILOT_REFERENCE_ONLINE', '0')
    matches = tools.call('search_sequence_references', {'query': 'Addgene 29659'})
    assert matches['records'][0]['id'] == 'macrolab:1S'
    loaded = tools.call('import_sequence_reference', {'reference_id': 'macrolab:1S'})
    assert loaded['record']['length_bp'] == 5661
    assert len(loaded['record']['features']) == 16
    opened = tools.call('open_sequence_map', {'attachment_id': loaded['attachment_id']})
    assert opened['interactive_view_url'] == loaded['interactive_view_url']
    doc = tools.call('assemble_research_report', {'title': 'Surface coating · research draft',
        'sections': [{'heading': 'Design status', 'content': 'Reference DNA only. No AMP has been inserted; formulation remains open.'}],
        'sequence_attachment_ids': [loaded['attachment_id']]})
    html = report_html(store, thread, doc['artifact_id'])
    assert 'sequence-embed' in html and 'data-feature="feature-16"' in html
    assert 'data-zoom="0.5"' in html and '5083–5100' in html
    assert 'candidate insertion not established' in html
    assert 'https://cdn' not in html
    assert '<script>' in html and 'src="http' not in html
    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store, thread, doc['artifact_id']))) as z:
        assert 'data-feature="feature-16"' in z.read('research-plan.html').decode()
    assert not store.snapshot(thread)['decisions']


def test_import_idempotence_original_integrity_and_isolation(work):
    store, thread, task, tools = work
    first = import_reference(store, thread, 'macrolab:1S', task)
    again = import_reference(store, thread, 'macrolab:1S', task)
    assert first['attachment_id'] == again['attachment_id'] and again['reused_existing_file']
    other = store.create_thread()['id']
    with pytest.raises(KeyError):
        packet_for_target(store, other, first['attachment_id'])
    from pathlib import Path
    file = store.attachment(thread, first['attachment_id'])
    assert Path(file['path']).read_bytes() == (RESOURCES / '1S.MacroLab.2014.gb').read_bytes()
    Path(file['path']).write_bytes(b'corrupted')
    with pytest.raises(ValueError, match='checksum'):
        packet_for_target(store, thread, first['attachment_id'])


@pytest.mark.parametrize('ident', ['http://127.0.0.1/secrets', 'ncbi:../../private', 'macrolab:unknown', 'ncbi:M77789'])
def test_no_arbitrary_urls_or_unversioned_accessions(work, ident):
    store, thread, task, _ = work
    with pytest.raises(ValueError):
        import_reference(store, thread, ident, task)
    assert not store.snapshot(thread)['attachments']


def test_changed_publisher_archive_is_not_silently_imported(work, monkeypatch):
    import studio.references as references
    monkeypatch.setattr(references, '_get', lambda *args, **kwargs: b'publisher changed its file')
    with pytest.raises(ValueError, match='archive changed'):
        import_reference(work[0], work[1], 'macrolab:1B', work[2])
    assert not work[0].snapshot(work[1])['attachments']


def test_unknown_search_terms_do_not_return_unrelated_catalog():
    assert search_references('zzzz_nonexistent_vector')['records'] == []


def test_report_read_supplies_version_for_update(work):
    store, thread, _, tools = work
    first = tools.call('save_document', {'title': 'Draft', 'content': 'Original.'})
    tools.call('read_document', {'artifact_id': first['id']})
    saved = tools.call('save_document', {'title': 'Draft', 'content': 'Updated.', 'artifact_id': first['id']})
    assert saved['version'] == 2
    assert store.snapshot(thread)['artifacts'][0]['content'] == 'Updated.'


def test_concurrent_disjoint_edits_are_preserved(work):
    store, thread, task, _ = work
    base = store.save_artifact(thread, 'Plan', 'Goal\n\nCarrier\n\nOpen questions\n')
    store.save_artifact(thread, 'My plan', 'Goal\n\nCarrier: my experience\n\nOpen questions\n', artifact_id=base['id'], version=1)
    result = save_research_document(store, thread, 'Plan', 'Goal: updated evidence\n\nCarrier\n\nOpen questions\n', artifact_id=base['id'], version=1, task_id=task)
    assert result['save_status'] == 'merged_non_overlapping_edits'
    assert 'my experience' in result['content'] and 'updated evidence' in result['content']
    assert result['title'] == 'My plan'


def test_conflicting_report_is_saved_as_reviewable_proposal(work):
    store, thread, task, _ = work
    base = store.save_artifact(thread, 'Plan', 'Carrier: unresolved\n')
    user = store.save_artifact(thread, 'Plan', 'Carrier: researcher choice\n', artifact_id=base['id'], version=1)
    result = save_research_document(store, thread, 'Plan', 'Carrier: proposed change\n', artifact_id=base['id'], version=1, task_id=task)
    assert result['requires_review'] and result['id'] != base['id']
    original = next(d for d in store.snapshot(thread)['artifacts'] if d['id'] == base['id'])
    assert original['content'] == user['content'] and original['version'] == 2
    again = save_research_document(store, thread, 'Plan', 'Carrier: proposed change\n', artifact_id=base['id'], version=1, task_id=task)
    assert again['id'] == result['id']


def test_missing_document_version_never_overwrites_current(work):
    store, thread, task, _ = work
    doc = store.save_artifact(thread, 'Plan', 'Human text')
    with pytest.raises(ValueError, match='Read document'):
        save_research_document(store, thread, 'Plan', 'Replace', artifact_id=doc['id'], task_id=task)
    assert store.snapshot(thread)['artifacts'][0]['content'] == 'Human text'


def test_embedded_map_endpoint_csp_and_foreign_record(work, monkeypatch):
    from api import studio
    store, thread, task, _ = work
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setenv('AMPILOT_AUTH_MODE', 'required')
    loaded = import_reference(store, thread, 'macrolab:1S', task)
    app=FastAPI(); app.include_router(studio.router)
    client=TestClient(app)
    url=f'/api/studio/threads/{thread}/sequence-embeds/{loaded["attachment_id"]}'
    response=client.get(url)
    assert response.status_code == 200 and 'data-feature="feature-16"' in response.text
    assert "script-src 'sha256-"+script_hash()+"'" in response.headers['content-security-policy']
    other=store.create_thread()['id']
    assert client.get(url.replace(thread, other)).status_code == 404


def test_concept_without_dna_has_no_embed_but_saved_choices_remain_accessible(work, monkeypatch):
    from api import studio
    store, thread, task, _ = work
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setenv('AMPILOT_AUTH_MODE', 'required')
    concept = {'affinity_tag': 'pending', 'fusion_partner': 'pending', 'candidate_ids': []}
    item = store.save_item(thread, task, 'construct', 'Concept only', 'DNA not supplied',
                           {'sequence_record': None, 'expression_concept': concept})
    app = FastAPI(); app.include_router(studio.router)
    client = TestClient(app)
    response = client.get(f'/api/studio/threads/{thread}/sequence-embeds/{item["id"]}')
    assert response.status_code == 204 and response.content == b''
    # The retained #sequence link opens SequenceExplorer, which reads this saved
    # construct and displays its concept state when no sequence record exists.
    saved = client.get(f'/api/studio/threads/{thread}/research/{item["id"]}')
    assert saved.status_code == 200
    assert saved.json()['payload']['expression_concept'] == concept
    assert saved.json()['payload']['sequence_record'] is None
    other = store.create_thread()['id']
    assert client.get(f'/api/studio/threads/{other}/sequence-embeds/{item["id"]}').status_code == 404


def test_annotation_text_is_never_executable_markup(work):
    store, thread, task, _ = work
    loaded=import_reference(store, thread, 'macrolab:1S', task)
    packet=packet_for_target(store, thread, loaded['attachment_id'])
    packet['record']['features'][0]['label']='</button><script>evil()</script>'
    result=map_fragment(packet)
    assert '<script>evil()' not in result and '&lt;script&gt;' in result


@pytest.mark.parametrize('query',['ACGT'*15,'https://private.example/file.gb','>private\nACGTACGT'])
def test_sequence_search_does_not_send_private_sequence_or_urls(query,monkeypatch):
    import studio.references as references
    monkeypatch.setattr(references,'_ncbi',lambda *args,**kwargs:pytest.fail('Private content reached external search'))
    with pytest.raises(ValueError):
        search_references(query,provider='ncbi')


@pytest.mark.parametrize('stateless',[False,True])
def test_guessed_next_version_cannot_bypass_a_concurrent_human_edit(work,stateless):
    store,thread,task,tools=work
    base=store.save_artifact(thread,'Plan','Carrier: undecided\n')
    tools.read_document(base['id'])
    human=store.save_artifact(thread,'Researcher title','Carrier: researcher choice\n',artifact_id=base['id'],version=1)
    if stateless:
        tools=StudioTools(store,thread,task)
    result=tools.save_document('Plan','Carrier: proposed rewrite\n',artifact_id=base['id'],version=2)
    assert result['requires_review'] and result['id']!=base['id']
    original=next(d for d in store.snapshot(thread)['artifacts'] if d['id']==base['id'])
    assert original['content']==human['content'] and original['title']=='Researcher title'


def test_agent_update_requires_an_actual_read_receipt(work):
    store,thread,_,tools=work
    base=store.save_artifact(thread,'Human draft','Keep this.')
    with pytest.raises(ValueError,match='Read document'):
        tools.save_document('Overwrite','New content',artifact_id=base['id'],version=1)
    assert store.snapshot(thread)['artifacts'][0]['content']=='Keep this.'


def test_literal_sequence_url_in_code_does_not_embed_a_map(work):
    store,thread,task,tools=work
    loaded=import_reference(store,thread,'macrolab:1S',task)
    doc=tools.save_document('Link syntax','```\n'+loaded['interactive_view_url']+'\n```')
    assert 'class="sequence-embed"' not in report_html(store,thread,doc['id'])


def test_mistyped_owned_reference_link_still_embeds_real_map(work):
    store,thread,task,tools=work
    loaded=tools.call('import_sequence_reference',{'reference_id':'macrolab:1S'})
    file_id=loaded['attachment_id']
    doc=tools.create_document('Reference',f'[Map](document:{file_id})')
    assert f'](/#sequence/{thread}/{file_id})' in doc['content']
    assert 'sequence-embed' in report_html(store,thread,doc['id'])
    other=store.create_thread()['id']
    with pytest.raises(ValueError,match='file ID'):
        save_research_document(store,other,'Not mine',f'[Map](document:{file_id})')
