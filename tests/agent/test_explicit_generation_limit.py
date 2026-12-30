import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.request_scope import generation_declined
from studio.input_needs import an_approved_batch_was_not_run
from studio.pipeline import outputs_the_researcher_approved


def snapshot(*texts):
    return {"messages": [{"role": "user", "text": text} for text in texts]}


@pytest.mark.parametrize("text", ["Do not search or generate candidates yet.",
    "Do not search, generate candidates, or ask another question.",
    "Please don't generate peptides.", "No new candidate generation.", "先不要生成候选，只解释。"])
def test_explicit_limits_override_inferred_approval(text):
    assert generation_declined(snapshot("Generate a batch of candidates.", text))
    assert generation_declined(snapshot(text, "Please explain the options."))
    assert not generation_declined(snapshot(text, "Now generate a batch of candidates."))


def test_a_clarification_does_not_carry_a_generation_approval_when_generation_is_excluded(tmp_path):
    store = StudioStore(tmp_path / "scope.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Ask what kind of food. Do not generate candidates yet.", "initial", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    tools.ask_researcher("What food?", "Food changes the contact conditions.",
        [{"label": "Dry foods", "description": "Low moisture."},
         {"label": "Fresh foods", "description": "High moisture."}], recommendation="Start with the intended food.",
        design_brief={"batch_size": 16, "length_range": [5, 48],
                      "generator_constraints": "Exploratory", "post_generation_checks": "Unknown",
                      "deliverables": ["candidates", "evaluation"]})
    question = store.snapshot(thread)["questions"][0]
    assert question["payload"]["design_brief"] is None
    second, _ = store.submit(thread, "Dry foods", "answer", [], question["id"])
    state = store.snapshot(thread)
    assert generation_declined(state)
    assert an_approved_batch_was_not_run(state, second["id"]) is None
    assert outputs_the_researcher_approved(state) == set()
    with pytest.raises(ValueError, match="explicitly asked not to generate"):
        StudioTools(store, thread, second["id"]).prepare_candidates(16, 5, 48, "packaging film")


def test_old_brief_cannot_override_a_new_explicit_limit():
    state = snapshot("Do not search, generate candidates, or ask another question.")
    state["questions"] = [{"status": "answered", "response": "Dry foods\n\nDo not generate candidates.",
        "payload": {"options": [{"label": "Dry foods"}], "design_brief": {
            "batch_size": 16, "length_range": [5, 48], "deliverables": ["candidates", "evaluation"]}}}]
    assert an_approved_batch_was_not_run(state, "current") is None
    assert outputs_the_researcher_approved(state) == set()
