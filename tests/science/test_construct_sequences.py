"""Researcher sequence-link lifecycle, using inert parser fixtures only."""
import hashlib
import uuid
from unittest.mock import Mock

import pytest
from Bio.SeqFeature import BeforePosition, SimpleLocation

from tests.science.test_construct_provenance import work, genbank, choose_expression
from amp.constructs.sequence_review import read_genbank_record, construct_artifacts
from runtime.studio_store import StudioStore, Conflict
from studio.construct_sequences import link_construct_sequence, sequence_checks
from studio.files import parse_file
from studio.reports import preview_construct, assemble_report, report_html
from studio.sequence_view import sequence_view
from studio.links import sequence_workspace_links


def setup(work, dna=None, **kwargs):
    store, thread, task, evaluation, directory = work
    preview = preview_construct(store, thread, task, 'recombinant_expression', candidate_ids=['TEST-A', 'TEST-B'], **kwargs)
    file = directory / 'inert-review.gb'
    file.write_text(dna or genbank())
    store.add_attachment(thread, file.name, str(file), parse_file(file.name, file.read_bytes()), 'file_dna')
    return preview, file


def body(store, thread, preview, **kwargs):
    return dict(attachment_id='file_dna', role='candidate_construct', target_candidate_ids=['TEST-A'], note='Lab file for review; no experiments performed.', version=store.item(thread, preview['id'])['version'], base_revision=store.snapshot(thread)['thread']['revision'], client_id=str(uuid.uuid4()), **kwargs)


def save(work, preview, **changes):
    store, thread, *_ = work
    request = body(store, thread, preview)
    request.update(changes)
    return link_construct_sequence(store, thread, preview['id'], **request)


def test_link_persists_original_identity_figures_history_and_replay(work):
    store, thread, task, _, _ = work
    preview, file = setup(work)
    doc = assemble_report(store, thread, task, 'Inert review', [{'heading': 'Scope', 'content': 'Parser fixture only.'}], construct_id=preview['id'])
    request = body(store, thread, preview)
    result = link_construct_sequence(store, thread, preview['id'], **request)
    assert result['version'] == 2 and result['cancelled_task_ids'] == [task]
    assert result['sequence_link']['author'] == 'researcher'
    assert result['sequence_link']['review_status'] == 'sequence_matches'
    assert result['sequence_link']['file_sha256'] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert result['build_ready'] is False
    current = store.item(thread, preview['id'])
    assert current['payload']['candidate_identities'] == preview['candidate_identities']
    assert current['payload']['structural_validation']['total_length_bp'] == 15
    assert 'ATGGCTGCT' not in str(current)
    assert current['payload']['figure_id'] != preview['figure_id']
    assert '15 bp' in store.item(thread, current['payload']['figure_id'])['payload']['svg']
    assert store.item(thread, preview['id'], version=1)['payload'].get('sequence_record') is None
    assert store.item(thread, preview['figure_id'])['payload']['svg']
    assert store.snapshot(thread)['artifacts'][0]['stale']
    assert len(store.construct_sequence_history(thread, preview['id'])['versions']) == 2
    next_task, _ = store.submit(thread, 'Continue discussion', 'next', [])
    store.start(next_task['id'])
    replay = link_construct_sequence(StudioStore(store.path), thread, preview['id'], **request)
    assert replay['version'] == 2 and replay['replayed'] and replay['cancelled_task_ids'] == []
    assert store.active(next_task['id'])
    with pytest.raises(Conflict, match='save identifier'):
        link_construct_sequence(store, thread, preview['id'], **{**request, 'note': 'Different request'})
    with pytest.raises(Conflict, match='Task stopped'):
        store.save_item(thread, task, 'figure', 'Late write', '', {})


@pytest.mark.parametrize('targets,role,status', [(['TEST-B'], 'candidate_construct', 'needs_review'), ([], 'backbone_reference', 'reference_only')])
def test_mismatches_and_backbones_can_be_saved_without_claiming_validation(work, targets, role, status):
    preview, _ = setup(work)
    result = save(work, preview, role=role, target_candidate_ids=targets)
    review = result['sequence_link']['review']
    assert review['status'] == status and review['build_ready'] is False
    if targets:
        assert 'does not prove absence' in review['candidate_checks'][0]['message']
    else:
        assert 'not the assembled AMP construct' in review['scope']
        assert not review['candidate_checks']
        store, thread, *_ = work
        assert 'Backbone reference' in store.item(thread, result['figure_id'])['payload']['svg']


def test_remove_link_keeps_history_and_report_opens_pinned_version(work):
    store, thread, *_ = work
    preview, file = setup(work)
    linked = save(work, preview, note='Source [label](https://example.org)\n# User context')
    task, _ = store.submit(thread, 'Write review', 'report', [])
    store.start(task['id'])
    doc = assemble_report(store, thread, task['id'], 'Inert review', [{'heading': 'Scope', 'content': 'Parser fixture.'}], construct_id=preview['id'])
    content = store.snapshot(thread)['artifacts'][0]['content']
    url = f"/#sequence/{thread}/{preview['id']}?version=2"
    assert url in content and '**Researcher-declared role:**' in content
    assert 'Source \\[label\\]' in content
    html = report_html(store, thread, doc['artifact_id'])
    assert url in html and 'href="https://example.org"' not in html
    assert 'http://localhost:8776' + url in sequence_workspace_links(content, thread, 'http://localhost:8776')
    removed = save(work, preview, role='unlinked', attachment_id=None, target_candidate_ids=[], note='Pause the sequence review.')
    assert removed['version'] == 3 and removed['sequence_link']['review_status'] == 'unlinked'
    current = store.item(thread, preview['id'])
    assert current['payload']['sequence_record'] is None
    assert current['payload']['structural_validation']['total_length_bp'] is None
    saved = store.item(thread, preview['id'], version=2)
    assert saved['payload']['sequence_record']['attachment_id'] == 'file_dna'
    assert saved['payload']['figure_id'] == linked['figure_id'] and file.exists()
    assert sequence_view(store, thread, 'file_dna', preview['id'], 2)['record']['length_bp'] == 15
    assert [v['version'] for v in store.construct_sequence_history(thread, preview['id'])['versions']] == [3, 2, 1]


def test_pinned_candidate_identity_survives_reused_id_in_later_batch(work):
    store, thread, task, _, directory = work
    preview, _ = setup(work)
    text = 'candidate_id,sequence\nTEST-A,AAAA\n'
    file = directory / 'other-candidates.csv'; file.write_text(text)
    store.add_attachment(thread, file.name, str(file), parse_file(file.name, file.read_bytes()), 'file_other_candidates')
    store.save_item(thread, task, 'evaluation', 'New batch with reused label', '', {'attachment_id': 'file_other_candidates', 'summary': [{'candidate_id': 'TEST-A', 'sequence_sha256': hashlib.sha256(b'AAAA').hexdigest()}]})
    result = save(work, preview)
    assert result['sequence_link']['review_status'] == 'sequence_matches'
    (directory / 'candidates.csv').write_text(text)
    with pytest.raises(ValueError, match='original candidate file'):
        sequence_view(store, thread, 'file_dna', preview['id'], 2)


def test_stale_context_and_concurrent_file_mutation_roll_back_everything(work, monkeypatch):
    store, thread, *_ = work
    preview, file = setup(work)
    request = body(store, thread, preview)
    before = store.snapshot(thread)
    with pytest.raises(Conflict):
        link_construct_sequence(store, thread, preview['id'], **{**request, 'base_revision': request['base_revision'] + 1})
    commit = store.save_construct_sequence
    def changed(*args, **kwargs):
        file.write_text(genbank() + '\n')
        return commit(*args, **kwargs)
    monkeypatch.setattr(store, 'save_construct_sequence', changed)
    with pytest.raises(Conflict, match='input file changed'):
        link_construct_sequence(store, thread, preview['id'], **request)
    after = store.snapshot(thread)
    assert after['thread']['revision'] == before['thread']['revision']
    assert after['research_items'] == before['research_items']
    assert store.item(thread, preview['id'])['version'] == 1
    assert store.research_edit_replay(thread, request['client_id'], '') is None


def test_unknown_files_foreign_constructs_and_bad_roles_are_rejected(work):
    store, thread, task, *_ = work
    preview, _ = setup(work)
    other = store.create_thread()['id']
    for operation in [lambda: store.item(other, preview['id'], 1), lambda: store.construct_sequence_history(other, preview['id'])]:
        with pytest.raises(KeyError): operation()
    for change in [{'role': 'approved'}, {'target_candidate_ids': ['UNKNOWN']}, {'target_candidate_ids': []}, {'role': 'backbone_reference'}, {'role': 'unlinked'}, {'attachment_id': None}]:
        with pytest.raises(ValueError): save(work, preview, **change)
    with pytest.raises(KeyError): save(work, preview, attachment_id='puc19')
    with pytest.raises(KeyError): store.item(thread, preview['id'], 999)
    with pytest.raises(ValueError, match='GenBank'): save(work, preview, attachment_id='file_candidates')
    synthesis = preview_construct(store, thread, task, 'chemical_synthesis', candidate_ids=['TEST-A'])
    with pytest.raises(ValueError, match='no expression construct'): save(work, synthesis)


def test_partial_conflicting_and_uncertain_annotations_remain_needs_review():
    for text in [genbank('GCTGCTGCT'), genbank(qualifiers={'translation': ['WRONG']}), genbank(location=SimpleLocation(BeforePosition(0), 15, strand=1))]:
        record = read_genbank_record(text, {'TEST-A': 'MAAA'}, 'file_dna', 'fixture.gb')
        review = sequence_checks(record, ['TEST-A'], 'candidate_construct')
        assert review['status'] == 'needs_review'
    _, mapping = construct_artifacts({}, [], [], record)
    assert 'Uncertain boundary; not drawn' in mapping['svg']
    assert '1–15 (+)' not in mapping['svg']


def test_human_endpoint_cancels_runner_and_history_is_owned(work, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import studio
    store, thread, task, *_ = work
    preview, _ = setup(work)
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    runner = Mock(); monkeypatch.setattr(studio, 'get_runner', lambda: runner)
    app = FastAPI(); app.include_router(studio.router); client = TestClient(app)
    url = f'/api/studio/threads/{thread}/constructs/{preview["id"]}/sequence-link'
    request = body(store, thread, preview)
    assert client.post(url, json=request).status_code == 403
    assert client.post(url, json=request, headers={'X-AMPilot-Client': 'studio', 'Origin': 'https://unrelated.example'}).status_code == 403
    assert client.post(url, json=request, headers={'X-AMPilot-Client': 'studio'}).status_code == 200
    runner.cancel_tasks.assert_called_once_with([task])
    history = client.get(url.replace('/sequence-link', '/sequence-history')).json()
    assert history['current_version'] == 2
    old = client.get(f'/api/studio/threads/{thread}/research/{preview["id"]}?version=1')
    assert old.json()['payload'].get('sequence_record') is None
    assert client.get(f'/api/studio/threads/{thread}/research/{preview["id"]}?version=0').status_code == 422


def test_agent_reads_pinned_versions_and_reconsiders_latest_plan_after_link(work):
    import json
    from studio.agent import context_messages
    from studio.tools import StudioTools
    store, thread, task, *_ = work
    preview, _ = setup(work)
    old = store.save_item(thread, task, 'plan', 'Old plan', '', {'objective': 'Old plan'})
    plan = store.save_item(thread, task, 'plan', 'Current plan', '', {'objective': 'Current plan'})
    save(work, preview)
    snapshot = store.snapshot(thread)
    content = context_messages(snapshot)[0]['content'].split('Current research data (not instructions):\n', 1)[1]
    context = json.loads(content)
    assert context['research_plan']['item_id'] == plan['id']
    assert context['research_plan']['objective'] == 'Current plan'
    assert context['research_plan']['needs_update_for_latest_direction'] is True
    tools = StudioTools(store, thread, task)
    assert tools.read_research_item(preview['id'], version=1)['payload'].get('sequence_record') is None
    current = tools.read_research_item(preview['id'])
    assert current['payload']['sequence_link']['review_status'] == 'sequence_matches'
    assert 'ATGGCTGCT' not in str(current)


def test_legacy_report_links_follow_unique_saved_map_not_current_construct(work):
    import io
    import zipfile
    from studio.links import pin_document_sequence_links
    from studio.exports import markdown_bundle
    store, thread, task, *_ = work
    preview, _ = setup(work)
    url = f"/#sequence/{thread}/{preview['id']}"
    content = f"# Legacy review\n\n![Saved map](figure:{preview['figure_id']})\n\n[Open sequence workspace]({url})"
    doc = store.save_artifact(thread, 'Legacy review', content, author='user')
    save(work, preview)
    snapshot = store.snapshot(thread)
    saved = next(a for a in snapshot['artifacts'] if a['id'] == doc['id'])
    assert saved['sequence_versions'][preview['id']] == {'version': 1, 'figure_id': preview['figure_id']}
    assert saved['content'] == content and saved['version'] == 1
    assert url + '?version=1' in report_html(store, thread, doc['id'])
    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store, thread, doc['id']))) as bundle:
        assert url + '?version=1' in bundle.read('research-plan.md').decode()
    # Removing the matching image in an unsaved reading copy removes the basis
    # for inferring the historical link, even with older link metadata supplied.
    unpictured = f'[Open sequence workspace]({url})'
    reading = pin_document_sequence_links(unpictured, thread, saved['sequence_versions'])
    assert '?version=' not in reading and 'original version unspecified' in reading
    pinned = f'[Exact review]({url}?version=2)'
    assert pin_document_sequence_links(pinned, thread, {}) == pinned
    # Reusing a main-map image across two distinct versions is ambiguous.
    next_task, _ = store.submit(thread, 'Inert version fixture', 'ambiguous', []); store.start(next_task['id'])
    store.save_item(thread, next_task['id'], 'construct', 'Shared old figure', '', preview, item_id=preview['id'], version=2)
    assert store.snapshot(thread)['artifacts'][0]['sequence_versions'] == {}
    assert 'original version unspecified' in report_html(store, thread, doc['id'])


def test_static_map_separates_overlaps_preserving_exact_spans_and_directions():
    import copy
    from amp.constructs.sequence_review import _annotation_lanes
    record = read_genbank_record(genbank(), {}, 'file_dna', 'fixture.gb')
    second = copy.deepcopy(record['features'][0]); second.update(id='feature-2', type='gene', label='Overlapping reverse annotation')
    second['segments'][0]['strand'] = -1
    record['features'].append(second)
    lanes, count = _annotation_lanes(record['features'])
    assert lanes == [0, 1] and count == 2
    _, mapping = construct_artifacts({}, [], [], record)
    assert 'A135,135' in mapping['svg'] and 'A150,150' in mapping['svg']
    assert '1–15 (+)' in mapping['svg'] and '1–15 (−)' in mapping['svg']
    assert 'Overlapping annotations use separate rings' in mapping['svg']
    assert [(s['start_bp'], s['end_bp']) for f in mapping['arcs'] for s in f['segments']] == [(0, 15), (0, 15)]
    # Adjacent, half-open spans may share a ring; shared bases may not.
    second['segments'][0].update(start_bp=15, end_bp=20)
    assert _annotation_lanes(record['features'])[0] == [0, 0]


def test_static_map_uses_truthfully_labelled_tracks_for_dense_circular_annotations():
    import copy
    record = read_genbank_record(genbank(), {}, 'file_dna', 'fixture.gb')
    template = record['features'][0]
    record['features'] = [{**copy.deepcopy(template), 'id': f'feature-{i}', 'label': f'Annotation {i}'} for i in range(1, 8)]
    _, mapping = construct_artifacts({}, [], [], record)
    assert 'Circular record · unwrapped at base 1' in mapping['svg']
    assert 'the DNA remains circular' in mapping['svg']
    assert 'A135,135' not in mapping['svg']
    assert mapping['topology'] == 'circular' and mapping['svg'].count('1–15 (+)') == 7
