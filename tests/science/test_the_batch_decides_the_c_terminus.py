"""A batch generated as an amide was evaluated as a free acid.

DESIGN_CONSTRAINTS carries c_terminal_amide, the decoder enforces it, and the manifest
records it. The saved candidate file does not: it holds candidate_id, sequence, hash,
batch id, source model and evidence type, so build_candidate_chemistry always fell
through to its free-acid default and every charge and mass was computed for a molecule
the batch had not specified -- about 1.0 low on the charge.

On a live chemical-synthesis run the approved brief said "+4 to +8, counted as the
C-terminal amide" and the batch was generated under c_terminal_amide true, while the
candidate table showed charges of 2.2 to 6.5 against that window. Nothing reconciled
them, because the two numbers were about two different molecules.

A candidate row that states its own terminus still wins; the batch only fills a silence.
"""
import pytest
from types import SimpleNamespace
from runtime.studio_store import StudioStore
from studio.research import evaluate_candidates

SEQ = "FELLPKAKNLGIEKVLNSLSKHK"   # K+R-D-E = +3; +4 once the C terminus is an amide.
CSV = ("candidate_id,sequence,sequence_sha256,batch_id,source_model,evidence_type\n"
       "AMP-4a946b-001," + SEQ + ",deadbeef,4a946b,TC-SRF,computational_proposal_unvalidated\n")


def thread_with_batch(tmp_path, amide):
    store = StudioStore(tmp_path / f'isolated-{int(bool(amide))}.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '做一批鼻喷雾抗菌肽候选。', 'request', [])
    store.start(task['id'])
    store.add_attachment(tid, 'candidates-4a946b.csv', 'unused',
                         {'format': 'csv', 'text': CSV,
                          'rows': [{'candidate_id': 'AMP-4a946b-001', 'sequence': SEQ}],
                          'columns': ['candidate_id', 'sequence']}, 'file_batch')
    manifest = {'batch_id': '4a946b', 'attachment_id': 'file_batch',
                'design_constraints': {'constraints': {'net_charge': [4, 8],
                                                       'c_terminal_amide': bool(amide)}}}
    store.save_item(tid, task['id'], 'generation', 'Generation', '', manifest)
    return store, tid, 'file_batch', task['id']


def charges(tmp_path, amide):
    store, tid, aid, task_id = thread_with_batch(tmp_path, amide)
    item = evaluate_candidates(store, tid, task_id, aid)
    row = (item.get('summary') or item.get('payload', {}).get('summary'))[0]
    return row


def test_a_batch_generated_as_an_amide_is_not_evaluated_as_a_free_acid(tmp_path):
    amide = charges(tmp_path, True)
    assert amide['formal_charge'] == 4, amide['formal_charge']


def test_a_batch_with_no_amidation_is_unchanged(tmp_path):
    free = charges(tmp_path, False)
    assert free['formal_charge'] == 3, free['formal_charge']


def test_the_amide_raises_the_ph_charge_by_about_one(tmp_path):
    # The free carboxylate is a whole negative charge at 7.4; removing it is the +1.
    free = charges(tmp_path, False)['charge']
    amide = charges(tmp_path, True)['charge']
    assert 0.9 <= amide - free <= 1.1, (free, amide)


def test_explicit_free_acid_overrides_batch_amide(tmp_path):
    """An explicit uploaded molecular form wins over the batch default."""
    store = StudioStore(tmp_path / 'stated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '评估这条肽。', 'request', [])
    store.start(task['id'])
    store.add_attachment(tid, 'candidates-4a946b.csv', 'unused',
                         {'format': 'csv', 'text': CSV,
                          'rows': [{'candidate_id': 'AMP-4a946b-001', 'sequence': SEQ,
                                    'c_terminus': 'free_c_terminus'}],
                          'columns': ['candidate_id', 'sequence', 'c_terminus']}, 'file_batch')
    manifest = {'batch_id': '4a946b', 'attachment_id': 'file_batch',
                'design_constraints': {'constraints': {'c_terminal_amide': True}}}
    store.save_item(tid, task['id'], 'generation', 'Generation', '', manifest)
    item = evaluate_candidates(store, tid, task['id'], 'file_batch')
    row = (item.get('summary') or item.get('payload', {}).get('summary'))[0]
    assert row['formal_charge'] == 3


@pytest.fixture(autouse=True)
def isolated_chemistry(monkeypatch):
    # No model/network/database result is needed to test persistence and chemistry.
    monkeypatch.setenv("AEGIS_ENABLE_ESM2_DOSSIER", "0")
    monkeypatch.setattr("amp.datahub.search_service.get_amp_database_service", lambda: SimpleNamespace(sequence_search=lambda *a, **k: {"matches": []}))
    monkeypatch.setattr("amp.tools.predictors.prewarm_external_models", lambda *a: {})
    monkeypatch.setattr("amp.tools.predictors.predict_candidate", lambda *a, **k: [])
    monkeypatch.setattr("amp.tools.predictor_quality.evaluate_predictor_readiness", lambda: {"models": []})
    monkeypatch.setattr("amp.analysis.ampselect_pipeline._run_ampselect_pipeline", lambda *a: {})


def test_mass_pi_and_saved_dossier_follow_the_same_form(tmp_path):
    free = charges(tmp_path, False)
    amide = charges(tmp_path, True)
    assert free['mass_da'] - amide['mass_da'] == pytest.approx(0.9848, abs=.002)
    assert amide['pi'] > free['pi']
    assert amide['c_terminus'] == 'c_terminal_amide'


def test_two_batches_in_one_thread_do_not_share_chemistry(tmp_path):
    store, tid, aid, task = thread_with_batch(tmp_path, True)
    original = store.attachment(tid, aid)['payload']
    store.add_attachment(tid, 'second.csv', 'unused', original, 'second_batch')
    store.save_item(tid, task, 'generation', 'Second', '', {'attachment_id': 'second_batch',
                    'design_constraints': {'constraints': {'c_terminal_amide': False}}})
    assert evaluate_candidates(store, tid, task, aid)['summary'][0]['formal_charge'] == 4
    assert evaluate_candidates(store, tid, task, 'second_batch')['summary'][0]['formal_charge'] == 3


def test_real_generation_writer_to_readback_and_exported_csv(tmp_path, monkeypatch):
    from studio import candidates
    from amp.generation import generator
    from amp.tools import tc_srf_attr_generator
    import csv, io
    checkpoint = tmp_path / 'weights'; checkpoint.write_bytes(b'fixture')
    runner = tmp_path / 'runner.py'; runner.write_text('# fixture')
    monkeypatch.setattr(tc_srf_attr_generator, 'tc_srf_configured', lambda: {
        'enabled': True, 'checkpoint': str(checkpoint), 'script': str(runner)})
    monkeypatch.setattr(candidates, 'runtime_root', lambda: tmp_path)
    def generate(state):
        state['candidate_sequences'] = [{'sequence': SEQ, 'source': 'fixture'}]
        state['generator_diagnostics'] = {'tc_srf_attr_generator': {'status': 'ok'}}
    monkeypatch.setattr(generator, 'candidate_generator_node', generate)
    store = StudioStore(tmp_path / 'real-writer.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, 'Create one candidate.', 'writer', [])
    store.start(task['id'])
    result = candidates.prepare_candidates(store, tid, task['id'], count=1, min_length=len(SEQ),
        max_length=len(SEQ), research_context='chemistry regression', design_constraints={'c_terminal_amide': True}, seed=2026)
    aid = result['attachment_id']
    attachment = store.attachment(tid, aid)
    assert attachment['payload']['rows'][0]['c_terminus'] == 'c_terminal_amide'
    # The actual downloadable candidate CSV, not a separately reconstructed fixture.
    assert list(csv.DictReader(io.StringIO(next((tmp_path / 'studio-files' / tid).glob('*.csv')).read_text())))[0]['c_terminus'] == 'c_terminal_amide'
    evaluated = evaluate_candidates(store, tid, task['id'], aid)
    assert evaluated['summary'][0]['formal_charge'] == 4
    saved = [i for i in store.snapshot(tid)['research_items'] if i['kind'] == 'evaluation'][-1]
    payload = store.item(tid, saved['id'])['payload']
    assert payload['summary'][0]['c_terminus'] == 'c_terminal_amide'
    assert payload['candidates'][0]['dossier']['candidate_dossier']['candidate_chemistry']['c_terminus'] == 'c_terminal_amide'


def test_historical_audit_is_read_only_and_flags_old_amide_evaluations(tmp_path):
    import hashlib
    from tools.audit_terminal_chemistry import audit
    store, tid, aid, task = thread_with_batch(tmp_path, True)
    store.save_item(tid, task, 'evaluation', 'Old', '', {'attachment_id': aid,
                    'summary': [{'candidate_id': 'old', 'formal_charge': 3}]})
    path = next(tmp_path.glob('isolated-*.sqlite'))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = audit(path)
    assert report['evaluations_needing_review'] == 1
    assert report['records'][0]['attachment_id'] == aid
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
