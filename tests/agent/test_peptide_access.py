import csv
from collections import Counter
import hashlib
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from runtime.studio_store import StudioStore
from studio.files import parse_file
from studio.peptides import peptide_packet, comparison_basis
from studio.tools import StudioTools


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv('AEGIS_RUNTIME_ROOT', str(tmp_path))
    store = StudioStore(tmp_path / 'test.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Show my sequences and create a proposed scrambled control', 'request-1', [])
    store.start(task['id'])
    sequence = 'ACDEFGHIKLMNPQ'
    raw = ('candidate_id,sequence,sequence_sha256\nAMP-test-001,' + sequence + ',' + hashlib.sha256(sequence.encode()).hexdigest() + '\n').encode()
    path = tmp_path / 'candidates.csv'; path.write_bytes(raw)
    store.add_attachment(thread, path.name, str(path), parse_file(path.name, raw), 'file_test')
    return store, thread, task['id'], sequence, path


def test_user_gets_verified_letters_while_model_only_gets_receipt(project):
    store, thread, task, seq, _ = project
    packet = peptide_packet(store, thread, 'file_test')
    assert packet['rows'][0]['sequence'] == seq
    result = StudioTools(store, thread, task).call('show_candidate_sequences', {'attachment_id':'file_test'})
    assert seq not in json.dumps(result)
    assert result['rows'][0]['sequence_sha256'] == hashlib.sha256(seq.encode()).hexdigest()
    assert result['download_url'].endswith('/files/file_test/download')


def test_corrupt_and_wrong_candidate_fail_without_fabricating(project):
    store, thread, _, _, path = project
    with pytest.raises(ValueError, match='not found'):
        peptide_packet(store, thread, 'file_test', ['invented'])
    path.write_text(path.read_text() + '\n')
    with pytest.raises(ValueError, match='checksum mismatch'):
        peptide_packet(store, thread, 'file_test')


def test_foreign_thread_cannot_get_sequence(project):
    store, _, _, _, _ = project
    other = store.create_thread()['id']
    with pytest.raises(KeyError):
        peptide_packet(store, other, 'file_test')


def test_scramble_is_saved_distinct_composition_matched_idempotent_and_redacted(project):
    store, thread, task, seq, _ = project
    tools = StudioTools(store, thread, task)
    args = {'attachment_id':'file_test','candidate_id':'AMP-test-001','seed':9}
    first = tools.call('create_scrambled_control', args)
    second = tools.call('create_scrambled_control', args)
    assert first['attachment_id'] == second['attachment_id']
    packet = peptide_packet(store, thread, first['attachment_id'])
    control = packet['rows'][0]['sequence']
    assert control != seq and Counter(control) == Counter(seq)
    assert control not in json.dumps(first) and seq not in json.dumps(first)
    assert packet['provenance']['status'] == 'proposed_sequence_order_control_unvalidated'
    assert packet['provenance']['parent_sequence_sha256'] == hashlib.sha256(seq.encode()).hexdigest()
    assert len(store.snapshot(thread)['attachments']) == 2


def test_scramble_read_only_and_cancelled_tasks_do_not_write(project):
    store, thread, task, _, _ = project
    with pytest.raises(ValueError, match='read-only'):
        StudioTools(store, thread).call('create_scrambled_control', {'attachment_id':'file_test','candidate_id':'AMP-test-001'})
    store.cancel(thread)
    with pytest.raises(ValueError, match='running'):
        StudioTools(store, thread, task).call('create_scrambled_control', {'attachment_id':'file_test','candidate_id':'AMP-test-001'})
    assert len(store.snapshot(thread)['attachments']) == 1


def test_homopolymer_cannot_be_mislabeled_a_distinct_scramble(project):
    store, thread, task, _, path = project
    raw = b'candidate_id,sequence\nmono,AAAAAAAAAAAA\n'
    p = path.parent / 'mono.csv'; p.write_bytes(raw)
    store.add_attachment(thread, p.name, str(p), parse_file(p.name, raw), 'file_mono')
    with pytest.raises(ValueError, match='homopolymer'):
        StudioTools(store, thread, task).call('create_scrambled_control', {'attachment_id':'file_mono','candidate_id':'mono'})


def test_comparison_preserves_values_validation_and_absence_of_neighbor_support():
    evidence = comparison_basis({'predictions':[{'model_name':'hc50', 'value':{'hc50_uM':27.6723}, 'metrics':{'r2':-0.0167}, 'supports_efficacy_or_safety_ranking':False}], 'neighbors':[]})
    assert evidence['endpoint_evidence'][0]['value']['hc50_uM'] == 27.6723
    assert evidence['endpoint_evidence'][0]['metrics']['r2'] < 0
    assert evidence['saved_neighbor_count'] == 0
    assert 'rank' not in evidence


def test_peptide_api_returns_no_store_and_obeys_thread_boundary(project, monkeypatch):
    from api import studio
    store, thread, _, seq, _ = project
    app = FastAPI(); app.include_router(studio.router)
    app.dependency_overrides[studio.local_request] = lambda: None
    monkeypatch.setattr(studio, 'get_store', lambda: store)
    with TestClient(app) as client:
        r = client.get(f'/api/studio/threads/{thread}/files/file_test/peptides')
        assert r.status_code == 200 and r.headers['cache-control'] == 'no-store'
        assert r.json()['rows'][0]['sequence'] == seq
        assert client.get('/api/studio/threads/thread_other/files/file_test/peptides').status_code == 404
