"""An agent's successful-sounding reply must agree with the saved document."""
import pytest

from runtime.studio_store import StudioStore
from studio.document_receipts import unsaved_document_claim
from studio.agent import StudioRunner

DOC = 'artifact_0123456789abcdef0123'


def snapshot(task='earlier'):
    return {'artifacts': [{'id': DOC, 'title': 'Report', 'version': 1, 'agent_task_id': task}],
            'deliveries': []}


@pytest.mark.parametrize('answer', [
    f'The report is now saved as version 2: [Report](document:{DOC}).',
    f'I have updated the report. [Open it](document:{DOC})',
    'Updated the report with your comparison table.',
    '报告已更新，加入了对比表。',
    '我已经更新了报告。',
])
def test_a_claim_without_a_saved_revision_is_rejected(answer):
    assert unsaved_document_claim(snapshot(), 'now', answer)


@pytest.mark.parametrize('answer', [
    'The existing report remains unchanged.',
    'I have not updated the report because the inputs are unchanged.',
    'I will update the report once you choose a food category.',
    'The report was saved in the earlier turn. No edits were made this time.',
    f'The report is saved here: [Report](document:{DOC}).',
    'Here is a proposed change to the report.',
    '> The report is now saved as version 2.\n\nThat claim was incorrect.',
    '```text\nUpdated the report\n```\n\nThis is an example message.',
])
def test_discussion_or_a_refusal_does_not_invent_a_save_obligation(answer):
    assert unsaved_document_claim(snapshot(), 'now', answer) is None


def test_receipt_must_belong_to_the_claimed_document():
    state = snapshot()
    state['artifacts'].append({'id': 'artifact_abcdef0123456789abcd', 'version': 1, 'agent_task_id': 'now'})
    assert unsaved_document_claim(state, 'now', f'The report is updated: [Report](document:{DOC})')
    state['artifacts'][0]['agent_task_id'] = 'now'
    assert unsaved_document_claim(state, 'now', f'The report is updated: [Report](document:{DOC})') is None
    # A reference to an older report outside the save claim is not a claim to update it.
    state['artifacts'][0]['agent_task_id'] = 'earlier'
    assert unsaved_document_claim(state, 'now',
        'Updated the report: [New](document:artifact_abcdef0123456789abcd).\n\n'
        f'Compare with [Earlier report](document:{DOC}).') is None


def test_failed_save_is_not_a_receipt():
    state = snapshot()
    state['deliveries'] = [{'task_id': 'now', 'artifact_id': DOC, 'status': 'failed'}]
    assert unsaved_document_claim(state, 'now', 'The report is now saved.')
    state['deliveries'][0]['status'] = 'saved'
    assert unsaved_document_claim(state, 'now', 'The report is now saved.') is None


@pytest.mark.parametrize('repair', [True, False])
def test_runtime_repairs_an_unverified_claim_or_preserves_the_original(tmp_path, monkeypatch, repair):
    monkeypatch.setenv('AMPILOT_RESEARCH_MODEL', 'test-model')
    monkeypatch.setenv('AMPILOT_ALLOWED_MODELS', 'test-model')
    monkeypatch.setenv('AEGIS_LLM_API_KEY', 'test-only')
    monkeypatch.setenv('AMPILOT_AGENT_ENGINE', 'compatible')
    store = StudioStore(tmp_path / 'receipt.sqlite')
    tid = store.create_thread()['id']
    doc = store.save_artifact(tid, 'Report', '# Report\n\nOriginal text.')
    task, _ = store.submit(tid, 'Revise the same report: add a short comparison table.', 'request', [])
    calls = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            calls.append(messages)
            if len(calls) > 1 and repair:
                assert any('no successful save receipt' in str(m.get('content')) for m in messages)
                store.save_artifact(tid, doc['title'], '# Report\n\nRevised comparison.',
                                    artifact_id=doc['id'], version=1, author='agent', task_id=task['id'])
            answer(f'The report is now saved as version 2: [Report](document:{doc["id"]}).', True)

    StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    result = store.snapshot(tid)
    assert len(calls) == (2 if repair else 3)
    assert result['artifacts'][0]['version'] == (2 if repair else 1)
    assert result['tasks'][-1]['status'] == ('completed' if repair else 'failed')
    if not repair:
        assert not any(m['role'] == 'assistant' for m in result['messages'])
        assert 'document update was not saved' in result['tasks'][-1]['error']
