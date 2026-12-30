"""A food-category answer must not release the provisional batch on its card."""
import json
import pytest

from runtime.studio_store import StudioStore
from studio.agent import agreed_deliverables
from studio.input_needs import an_approved_batch_was_not_run
from studio.pipeline import outputs_on_the_menu, outputs_the_researcher_approved
from studio.tools import StudioTools
from studio import turn_steps


BRIEF = {"batch_size": 16, "length_range": [12, 24],
         "generator_constraints": "Provisional only; actual generation constraints remain unset.",
         "post_generation_checks": "Performance remains unmeasured.",
         "deliverables": ["candidates", "evaluation", "formulation", "illustrated_report"]}


def workspace(tmp_path):
    store = StudioStore(tmp_path / "clarification.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Compare hypothetical coating candidates and save a report.",
                           "initial-request", [])
    store.start(task["id"])
    return store, thread, task["id"]


def answer_card(store, thread, task, *, kind="clarification", label="Fresh produce", brief=None):
    question = store.ask_question(thread, task, "Which application?", "It sets the context.",
        [{"label": label, "description": "Use this option."},
         {"label": "Another direction", "description": "Revise the context."}],
        question_kind=kind, design_brief=brief or BRIEF)
    follow, _ = store.submit(thread, label, "answer-" + question["id"], [], question["id"])
    store.start(follow["id"])
    return follow["id"]


def test_factual_answer_neither_approves_nor_owes_a_batch(tmp_path, monkeypatch):
    store, thread, task = workspace(tmp_path)
    task = answer_card(store, thread, task)
    snapshot = store.snapshot(thread)
    assert snapshot["questions"][-1]["payload"]["design_brief_role"] == "provisional"
    assert outputs_the_researcher_approved(snapshot) == set()
    assert outputs_on_the_menu(snapshot) is None  # Not an explicit empty approval.
    assert agreed_deliverables(snapshot) == []
    assert an_approved_batch_was_not_run(snapshot, task) is None
    assert turn_steps.initialize(store, thread, task, snapshot) is None
    assert store.snapshot(thread)["execution_steps"] == []
    assert store.snapshot(thread)["decisions"] == []

    def must_not_generate(*args, **kwargs):
        pytest.fail("An application clarification reached the generator")
    monkeypatch.setattr("studio.candidates.prepare_candidates", must_not_generate)
    with pytest.raises(ValueError, match="answered clarification.*does not approve"):
        StudioTools(store, thread, task).prepare_candidates(16, 12, 24, "Synthetic QA")


def test_later_clarification_cannot_shrink_or_replace_approved_parameters(tmp_path, monkeypatch):
    store, thread, task = workspace(tmp_path)
    task = answer_card(store, thread, task, kind="decision", label="Run this batch")
    narrower = {**BRIEF, "batch_size": 8, "length_range": [12, 16],
                "deliverables": ["candidates", "evaluation"]}
    task = answer_card(store, thread, task, brief=narrower)
    snapshot = store.snapshot(thread)
    assert outputs_the_researcher_approved(snapshot) == {
        "generation", "evaluation", "formulation", "illustrated_report"}
    assert agreed_deliverables(snapshot) == BRIEF["deliverables"]
    scope = turn_steps.initialize(store, thread, task, snapshot)
    assert scope["outputs"] == ["evaluation", "generation"]
    assert set(scope["project_outputs"]) == outputs_the_researcher_approved(snapshot)
    calls = []
    monkeypatch.setattr("studio.candidates.prepare_candidates",
                        lambda *args, **kwargs: calls.append(kwargs) or {"count": kwargs["count"]})
    tools = StudioTools(store, thread, task)
    assert tools.prepare_candidates(16, 12, 24, "Synthetic QA")["count"] == 16
    with pytest.raises(ValueError, match="Generation parameters differ"):
        tools.prepare_candidates(8, 12, 16, "Synthetic QA")
    assert len(calls) == 1


@pytest.mark.parametrize("kind", ["decision", "execution"])
def test_explicit_batch_approval_still_opens_only_computation(tmp_path, monkeypatch, kind):
    store, thread, task = workspace(tmp_path)
    task = answer_card(store, thread, task, kind=kind, label="Run this batch")
    snapshot = store.snapshot(thread)
    assert snapshot["questions"][-1]["payload"]["design_brief_role"] == "approval"
    scope = turn_steps.initialize(store, thread, task, snapshot)
    assert scope["outputs"] == ["evaluation", "generation"]
    assert an_approved_batch_was_not_run(snapshot, task)
    monkeypatch.setattr("studio.candidates.prepare_candidates", lambda *a, **kw: {"count": kw["count"]})
    assert StudioTools(store, thread, task).prepare_candidates(16, 12, 24, "Synthetic QA")["count"] == 16


def test_unmarked_historical_default_kind_keeps_scope_and_numeric_guards(tmp_path, monkeypatch):
    store, thread, task = workspace(tmp_path)
    task = answer_card(store, thread, task, label="Run this batch")
    # Before the marker existed, real approvals also persisted the default kind.
    # Do not infer a new meaning for those records or migrate their wording.
    with store.connect(True) as db:
        question = db.execute("SELECT id,payload FROM questions WHERE thread_id=?", (thread,)).fetchone()
        payload = json.loads(question["payload"])
        assert payload["question_kind"] == "clarification"
        payload.pop("design_brief_role")
        db.execute("UPDATE questions SET payload=? WHERE id=?", (json.dumps(payload), question["id"]))
    store.save_item(thread, task, "generation", "Prior generated batch", "Synthetic fixture", {})
    snapshot = store.snapshot(thread)
    expected = {"generation", "evaluation", "formulation", "illustrated_report"}
    assert outputs_the_researcher_approved(snapshot) == expected
    assert outputs_on_the_menu(snapshot) == expected
    assert agreed_deliverables(snapshot) == BRIEF["deliverables"]
    calls = []
    monkeypatch.setattr("studio.candidates.prepare_candidates",
                        lambda *a, **kw: calls.append(kw) or {"count": kw["count"]})
    tools = StudioTools(store, thread, task)
    with pytest.raises(ValueError, match="Generation parameters differ"):
        tools.prepare_candidates(8, 12, 16, "Synthetic QA")
    assert calls == []
    assert tools.prepare_candidates(16, 12, 24, "Synthetic QA")["count"] == 16
