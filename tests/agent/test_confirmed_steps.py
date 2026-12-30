import json

import pytest

from runtime.studio_store import StudioStore
from studio import turn_steps
from studio.tools import StudioTools
from studio.agent import StudioRunner


def confirmed(tmp_path):
    store = StudioStore(tmp_path / "steps.sqlite")
    thread = store.create_thread()["id"]
    original, _ = store.submit(thread, "Compare candidates and prepare a formulation and report.", "start", [])
    store.start(original["id"])
    question = store.ask_question(thread, original["id"], "Confirm the design?", "Check the scope.",
        [{"label": "Confirm", "description": "Use this brief."}, {"label": "Revise", "description": "Change the brief."}],
        question_kind="decision", design_brief={"batch_size": 16, "length_range": [12, 30], "deliverables":
                      ["candidates", "evaluation", "formulation", "illustrated_report"]})
    task, _ = store.submit(thread, "Confirm", "confirmed", [], question["id"])
    return store, thread, task["id"]


def save_computation(store, thread, task):
    store.save_item(thread, task, "generation", "Synthetic QA batch", "Fixture only", {})
    store.save_item(thread, task, "evaluation", "Synthetic QA evaluation", "Fixture only", {"summary": []})


def test_confirm_limits_one_step_and_preserves_the_project(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    scope = turn_steps.initialize(store, thread, task, store.snapshot(thread))
    assert scope["outputs"] == ["evaluation", "generation"]
    assert scope["project_outputs"] == ["evaluation", "formulation", "generation", "illustrated_report"]
    tools = StudioTools(store, thread, task)
    plan = tools.update_research_plan(objective="Compare the design", required_outputs=scope["project_outputs"],
        work_items=[{"id": "later", "title": "Prepare the final report", "status": "planned"}])
    saved = store.item(thread, plan["id"])["payload"]
    assert saved["required_outputs"] == ["evaluation", "generation"]
    assert saved["work_items"][0]["scope"] == "ongoing"
    save_computation(store, thread, task)
    # Actual output cannot expand this turn's scope, even on reinitialization.
    assert turn_steps.initialize(store, thread, task, store.snapshot(thread)) == scope
    with pytest.raises(ValueError, match="later step"):
        tools.call("review_formulation", {})
    with pytest.raises(ValueError, match="later step"):
        tools.call("update_document", {})


def test_next_confirmation_opens_only_formulation_and_never_repeats_generation(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    scope = turn_steps.initialize(store, thread, task, store.snapshot(thread))
    save_computation(store, thread, task)
    snapshot = store.snapshot(thread)
    snapshot["next_step"] = {}  # Exercise the fallback when there is no scientific fork.
    q = turn_steps.checkpoint(store, thread, task, snapshot, scope)
    assert q["execution_step"]["outputs"] == ["formulation"]
    assert not any('\u4e00' <= c <= '\u9fff' for c in json.dumps(q, ensure_ascii=False))
    assert turn_steps.checkpoint(store, thread, task, store.snapshot(thread), scope) is None
    next_task, _ = store.submit(thread, q["options"][0]["label"], "continue", [], q["id"])
    scope2 = turn_steps.initialize(store, thread, next_task["id"], store.snapshot(thread))
    assert scope2["outputs"] == ["formulation"]
    assert set(turn_steps.withheld_tools(["prepare_candidates", "review_formulation", "save_document"], scope2)) == {
        "prepare_candidates", "save_document"}


def test_review_option_and_free_text_do_not_start_the_next_stage(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    scope = turn_steps.initialize(store, thread, task, store.snapshot(thread))
    save_computation(store, thread, task)
    snapshot = store.snapshot(thread); snapshot["next_step"] = {}
    q = turn_steps.checkpoint(store, thread, task, snapshot, scope)
    review, _ = store.submit(thread, q["options"][1]["label"], "review", [], q["id"])
    scope2 = turn_steps.initialize(store, thread, review["id"], store.snapshot(thread))
    assert scope2["outputs"] == []
    assert turn_steps.withheld_tools(["review_formulation"], scope2) == ["review_formulation"]


def test_retry_keeps_the_same_step_even_when_its_work_was_saved(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    scope = turn_steps.initialize(store, thread, task, store.snapshot(thread))
    save_computation(store, thread, task)
    store.finish(thread, task, "failed", "Interrupted after saving.")
    retry, _ = store.retry(thread, task, "retry")
    resumed = turn_steps.initialize(store, thread, retry["id"], store.snapshot(thread))
    assert resumed["outputs"] == scope["outputs"]
    assert "review_formulation" in turn_steps.withheld_tools(["review_formulation"], resumed)


def test_ordinary_new_message_can_change_direction(tmp_path):
    store, thread, task = confirmed(tmp_path)
    later, _ = store.submit(thread, "Just explain the saved report.", "new-direction", [])
    assert turn_steps.initialize(store, thread, later["id"], store.snapshot(thread)) is None


def test_later_choice_after_a_delivered_brief_still_stops_after_one_stage(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    save_computation(store, thread, task)
    # The older first-round brief only covered the batch; it has been fulfilled.
    with store.connect(True) as db:
        q = db.execute("SELECT id,payload FROM questions WHERE thread_id=?", (thread,)).fetchone()
        payload = json.loads(q["payload"])
        payload["approved_deliverables"] = ["candidates", "evaluation"]
        db.execute("UPDATE questions SET payload=? WHERE id=?", (json.dumps(payload), q["id"]))
    choice = store.ask_question(thread, task, "Which candidate?", "Choose what to compare.",
        [{"label": "Compare the selected panel", "description": "Use the saved candidates."},
         {"label": "Review the panel", "description": "Explain it first."}])
    follow, _ = store.submit(thread, choice["options"][0]["label"], "selection", [], choice["id"])
    scope = turn_steps.initialize(store, thread, follow["id"], store.snapshot(thread))
    assert scope["key"] == "choose_step"
    fixed = turn_steps.claim(store, thread, follow["id"], "review_formulation")
    assert fixed["outputs"] == ["formulation"]
    assert turn_steps.withheld_tools(["prepare_candidates", "save_document"], fixed) == ["prepare_candidates", "save_document"]


def test_next_confirm_can_reach_the_report_without_repeating_formulation(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    save_computation(store, thread, task)
    store.save_item(thread, task, "formulation", "QA formulation", "Fixture only", {})
    scope = {"outputs": ["formulation"], "key": "formulation", "project_outputs": ["formulation", "illustrated_report"]}
    snapshot = store.snapshot(thread); snapshot["next_step"] = {}
    q = turn_steps.checkpoint(store, thread, task, snapshot, scope)
    follow, _ = store.submit(thread, q["options"][0]["label"], "report", [], q["id"])
    fixed = turn_steps.initialize(store, thread, follow["id"], store.snapshot(thread))
    assert fixed["outputs"] == ["illustrated_report"]
    assert turn_steps.withheld_tools(["save_document"], fixed) == []
    assert turn_steps.withheld_tools(["review_formulation"], fixed) == ["review_formulation"]


@pytest.mark.parametrize("scientific_fork", [False, True])
def test_completed_literature_report_does_not_offer_an_unrequested_batch(tmp_path, scientific_fork):
    store = StudioStore(tmp_path / "literature.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Save a conceptual comparison. Do not generate sequences.", "report", [])
    store.start(task["id"])
    store.save_artifact(thread, "Comparison", "A conceptual literature comparison.", task_id=task["id"])
    snapshot = store.snapshot(thread)
    snapshot["next_step"] = {
        "name": "Generate candidates", "closed_by": ["prepare_candidates"],
        "needs_the_researcher": scientific_fork, "question": "Which batch?", "gives": "A batch",
        "options": [{"label": "Small", "description": "A small batch."},
                    {"label": "Large", "description": "A large batch."}],
    }
    scope = {"key": "report", "outputs": ["illustrated_report"], "project_outputs": ["illustrated_report"]}
    assert turn_steps.checkpoint(store, thread, task["id"], snapshot, scope) is None
    assert store.snapshot(thread)["questions"] == []
    # Finishing the report does not discard other genuinely requested work.
    if not scientific_fork:
        scope["project_outputs"].append("formulation")
        question = turn_steps.checkpoint(store, thread, task["id"], snapshot, scope)
        assert question["execution_step"]["outputs"] == ["formulation"]


def test_chemical_order_step_does_not_wait_for_a_plasmid_map(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    store.emit(thread, task, "turn.step_scope", {"key": "choose_step", "outputs": ["interactive_map", "production_order"], "project_outputs": []})
    fixed = turn_steps.claim(store, thread, task, "synthesis_order_form")
    assert fixed["outputs"] == ["production_order"]
    store.emit(thread, task, "research.milestone", {"kind": "production_route", "route": "chemical synthesis"})
    assert turn_steps.delivered(store.snapshot(thread), fixed)


@pytest.mark.parametrize("avoid_new_generation", [False, True])
def test_later_expression_choice_does_not_reopen_a_delivered_first_brief(tmp_path, avoid_new_generation):
    from studio.pipeline import outputs_on_the_menu
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    save_computation(store, thread, task)
    with store.connect(True) as db:
        row = db.execute("SELECT id,payload FROM questions WHERE thread_id=?", (thread,)).fetchone()
        payload = json.loads(row["payload"])
        payload["approved_deliverables"] = ["candidates", "evaluation"]
        db.execute("UPDATE questions SET payload=? WHERE id=?", (json.dumps(payload), row["id"]))
    q = store.ask_question(thread, task, "Which route?", "Choose the next work.",
        [{"label":"Recombinant expression", "description":"Design a construct."},
         {"label":"Chemical synthesis", "description":"Prepare an order specification."}])
    later, _ = store.submit(thread, "Recombinant expression", "later-route", [], q["id"])
    if avoid_new_generation:
        later, _ = store.submit(thread, "Complete the final report. No new candidate generation.", "report-only", [])
    snapshot = store.snapshot(thread)
    assert "illustrated_report" in outputs_on_the_menu(snapshot, later["id"])
    if avoid_new_generation:
        assert "generation" not in outputs_on_the_menu(snapshot, later["id"])
        return
    assert turn_steps.initialize(store, thread, later["id"], snapshot)["key"] == "choose_step"
    assert turn_steps.claim(store, thread, later["id"], "synthesis_order_form")["outputs"] == ["production_order"]


def test_runner_hides_downstream_tools_and_stops_at_a_durable_question(tmp_path, monkeypatch):
    store, thread, task = confirmed(tmp_path)
    seen = []
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            seen.append({s["name"] for s in specs})
            assert "STEP BOUNDARY" in json.dumps(messages)
            assert "prepare_candidates" in seen[-1]
            assert not {"review_formulation", "save_document", "synthesis_order_form"} & seen[-1]
            save_computation(store, thread, task)
            answer("The synthetic fixture results are saved for review.", True)
    monkeypatch.setattr("studio.claim_review.answer_needs_claim_review", lambda *args: False)
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    snap = store.snapshot(thread)
    assert len(seen) == 1
    assert next(t for t in snap["tasks"] if t["id"] == task)["status"] == "waiting"
    assert len([q for q in snap["questions"] if q["status"] == "pending"]) == 1
    assert not any(i["kind"] == "formulation" for i in snap["research_items"])
    assert not snap["artifacts"]


def test_same_completion_cannot_execute_a_later_stage(tmp_path, monkeypatch):
    store, thread, task = confirmed(tmp_path)
    attempted = []
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            save_computation(store, thread, task)
            # Simulate a provider returning a tool not present in its menu.
            invoke("review_formulation", {"candidate_ids": [], "application": "QA"})
            attempted.append("should not reach this")
    monkeypatch.setattr(StudioTools, "validate_arguments", lambda *args: None)
    monkeypatch.setattr("studio.claim_review.answer_needs_claim_review", lambda *args: False)
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    assert attempted == []
    assert store.snapshot(thread)["tasks"][-1]["status"] == "waiting"


def test_no_downstream_checkpoint_before_a_real_candidate_choice(tmp_path):
    store, thread, task = confirmed(tmp_path)
    store.start(task)
    scope = turn_steps.initialize(store, thread, task, store.snapshot(thread))
    save_computation(store, thread, task)
    store.save_item(thread, task, "evaluation", "Actual candidates", "One candidate",
                    {"summary": [{"candidate_id": "AMP-abcdef-001"}]})
    snapshot = store.snapshot(thread)
    snapshot["next_step"] = {}
    assert turn_steps.checkpoint(store, thread, task, snapshot, scope) is None
    store.record_decision(thread, "Candidate choice", "Use AMP-abcdef-001", "choose-001",
                          snapshot["thread"]["revision"])
    later, _ = store.submit(thread, "Continue", "after-choice", [])
    store.start(later["id"])
    snapshot = store.snapshot(thread); snapshot["next_step"] = {}
    assert turn_steps.checkpoint(store, thread, later["id"], snapshot, scope)["execution_step"]["outputs"] == ["formulation"]
