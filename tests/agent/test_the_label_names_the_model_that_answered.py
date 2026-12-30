"""A task records the model it was asked for and the models that actually answered.

Migration 3 is called "a task records the model it ran on" and records the model it was
asked to run on. Those are the same fact until an upstream pool fills: a live dev turn
requested gpt-5.4-mini, whose pool was saturated, was answered by claude-haiku-5-5 after
the engine walked to the next allowed model, and the label under the reply went on
reading "GPT-5.4 mini". On a measurement workbench that is a provenance error -- every
other number in the interface says which model produced it.

The engine already emits an engine.attempt per attempt with its model and outcome. These
tests are on the funnel that turns those into the row the interface reads.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner


@pytest.fixture(autouse=True)
def mock_model_configuration(monkeypatch):
    # Historical model IDs exercise attribution only; no provider requests run.
    monkeypatch.setenv("AMPILOT_RESEARCH_MODEL", "gpt-5.4-mini")
    monkeypatch.setenv("AMPILOT_ALLOWED_MODELS", "gpt-5.4-mini")


def answered(tmp_path, attempts):
    """Run a turn whose attempts end in the given (model, outcome) pairs."""
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, 'Design an AMP coating.', 'request', [], model='gpt-5.4-mini')

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            for n, (model, outcome) in enumerate(attempts):
                progress('engine.attempt', {'attempt_id': f'a{n}', 'attempt': 'primary',
                                            'model': model, 'outcome': outcome,
                                            'seconds': 1.0, 'received_any_bytes': True})
            answer('done', True)

    StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    row = next(t for t in store.snapshot(tid)['tasks'] if t['id'] == task['id'])
    return row


def test_the_model_that_answered_is_recorded_beside_the_one_requested(tmp_path):
    row = answered(tmp_path, [('claude-haiku-5-5', 'answered')])
    assert row['model'] == 'gpt-5.4-mini', 'the request the researcher made is still on the row'
    assert row['answered_by'] == 'claude-haiku-5-5'


def test_a_turn_that_switched_model_records_both_in_order(tmp_path):
    row = answered(tmp_path, [('gpt-5.4-mini', 'answered'), ('claude-haiku-5-5', 'answered')])
    assert row['answered_by'] == 'gpt-5.4-mini,claude-haiku-5-5'


def test_the_same_model_answering_repeatedly_is_recorded_once(tmp_path):
    row = answered(tmp_path, [('claude-sonnet-5-5', 'answered')] * 4)
    assert row['answered_by'] == 'claude-sonnet-5-5'


def test_an_attempt_that_did_not_answer_is_not_an_author(tmp_path):
    # superseded is a hedge losing to its sibling, deadline is a stall, cancelled is the
    # turn stopping. None of them produced any of the text.
    row = answered(tmp_path, [('claude-opus-4-7', 'superseded'), ('grok-4.7', 'deadline'),
                              ('glm-5.3', 'cancelled'), ('claude-haiku-5-5', 'answered')])
    assert row['answered_by'] == 'claude-haiku-5-5'


def test_a_turn_where_nothing_answered_claims_no_author(tmp_path):
    row = answered(tmp_path, [('gpt-5.4-mini', 'deadline')])
    assert row['answered_by'] == ''


def test_an_existing_database_gains_the_column(tmp_path):
    # The live databases predate it, and the interface reads this row on every message.
    first = StudioStore(tmp_path / 'existing.sqlite')
    tid = first.create_thread()['id']
    first.submit(tid, 'Design an AMP coating.', 'request', [], model='glm-5.3')
    reopened = StudioStore(tmp_path / 'existing.sqlite')
    assert 'answered_by' in reopened.snapshot(tid)['tasks'][0]
