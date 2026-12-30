"""Real workflow regressions: a promised card and the context people choose from."""
import pytest

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.input_needs import asked_in_prose_instead_of_on_a_card
from studio.turn_steps import incomplete_instruction


@pytest.mark.parametrize("answer", [
    "Below is the brief I intend to run, followed by one question that changes the generator.\n\n16 candidates, 12–24 residues. Nothing has been generated.",
    "Review the saved result and choose from the options below. The alternatives stay open.",
    "下面有一个确认问题。这一轮先比较候选，还没有开始生成。",
])
def test_a_promised_question_cannot_end_without_a_card(answer):
    snapshot = {"questions": []}
    assert asked_in_prose_instead_of_on_a_card(snapshot, answer, [], "task")
    snapshot["questions"] = [{"task_id": "task"}]
    assert asked_in_prose_instead_of_on_a_card(snapshot, answer, [], "task") is None


@pytest.mark.parametrize("answer", [
    "I can compare candidate properties, review evidence and prepare a report.",
    "A design workflow has a comparison followed by a decision. This is just an explanation.",
    "> Below is the brief, followed by one question.\n\nThat sentence is a quotation from your report.",
])
def test_ordinary_answers_do_not_acquire_an_intake_card(answer):
    assert asked_in_prose_instead_of_on_a_card({"questions": []}, answer, [], "task") is None


def test_the_runner_repairs_the_missing_card_before_publishing(tmp_path):
    store = StudioStore(tmp_path / "questions.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Help compare coating options. Use English.", "first-turn", [])
    calls = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            calls.append(messages)
            if len(calls) == 1:
                answer("Here is the comparison, followed by one question. The container material is unknown.", True)
            else:
                invoke("ask_researcher", {
                    "question": "What are the containers made of?",
                    "why_it_matters": "The surface changes the attachment options.",
                    "options": [{"label": "Plastic containers", "description": "Compare polymer coatings."},
                                {"label": "Glass containers", "description": "Compare glass coatings."}],
                    "recommendation": "Use the material you actually have; if unknown, leave it open.",
                })

    StudioRunner(store, engine_factory=Engine, reviews_claims=False).run(thread, task["id"])
    snapshot = store.snapshot(thread)
    assert len(calls) == 2
    assert snapshot["tasks"][-1]["status"] == "waiting"
    assert len([q for q in snapshot["questions"] if q["status"] == "pending"]) == 1


def test_a_waiting_card_keeps_the_reviewed_context_used_in_chat(tmp_path):
    store = StudioStore(tmp_path / "context.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Compare coating choices.", "context-turn", [])
    store.start(task["id"])
    card = store.ask_question(thread, task["id"], "Which route?", "Changes the coating.",
        [{"label": "Attached", "description": "Retain at the surface."},
         {"label": "Releasing", "description": "Allow release."}],
        decision_context="Attachment is required.", question_kind="decision")
    reviewed = "Attachment usually needs surface activation. Attached versus releasing is still open."
    store.answer(thread, task["id"], reviewed)
    store.finish(thread, task["id"], "waiting")
    snapshot = store.snapshot(thread)
    assert snapshot["questions"][0]["payload"]["decision_context"] == reviewed
    store.submit(thread, "Attached", "choose-route", [], card["id"])
    assert store.snapshot(thread)["decisions"][0]["payload"]["proposal_context"] == reviewed


def test_reference_backbone_does_not_silently_end_a_production_step():
    scope = {"key": "production", "outputs": ["interactive_map"]}
    snapshot = {"attachments": [{"id": "reference", "kind": "sequence"}], "questions": []}
    assert "ask_researcher" in incomplete_instruction(snapshot, scope)
    snapshot["questions"] = [{"status": "pending"}]
    assert incomplete_instruction(snapshot, scope) is None
    assert incomplete_instruction({}, {"key": "review", "outputs": []}) is None
