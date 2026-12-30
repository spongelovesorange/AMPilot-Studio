"""The final exported tool schema must not invite an unusable factual card.

Two fresh live turns sent empty options because a later TOOL_SPECS override
explicitly allowed them, although the runtime always requires two alternatives.
Check the exported schema after every override and the saved-need inheritance path.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools, TOOL_SPECS


ASK = next(spec for spec in TOOL_SPECS if spec["name"] == "ask_researcher")
PLAN = next(spec for spec in TOOL_SPECS if spec["name"] == "update_research_plan")
OPTIONS = [
    {"label": "Whole produce", "description": "Intact food surfaces contact the tray."},
    {"label": "Cut produce", "description": "Exposed cut surfaces contact the tray."},
]
RECOMMENDATION = "Choose the food format you actually use; neither is assumed for you."


@pytest.mark.parametrize("options", [[], OPTIONS[:1]])
def test_exported_schema_rejects_the_empty_factual_card_before_dispatch(options):
    with pytest.raises(ValueError, match="options"):
        StudioTools.validate_arguments("ask_researcher", {
            "question_kind": "clarification", "question": "Which food format is this for?",
            "why_it_matters": "The contact conditions differ.", "options": options,
            "recommendation": RECOMMENDATION,
        })


def test_published_instructions_have_no_factual_question_exemption():
    fields = ASK["parameters"]["properties"]
    assert fields["options"]["minItems"] == 2
    assert "including factual clarification" in ASK["description"]
    assert "may have no options" not in ASK["description"]
    assert "factual question with no options" not in fields["recommendation"]["description"]
    assert "Never invent an ID" in fields["input_id"]["description"]
    assert "Omit for a new direct question" in fields["input_id"]["description"]
    need_description = PLAN["parameters"]["properties"]["input_needs"]["description"]
    assert "including factual questions" in need_description
    assert '"what is your strain" does not' not in need_description


def test_omitted_fields_still_inherit_a_recorded_open_need(tmp_path):
    store = StudioStore(tmp_path / "inherited-card.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Compare reusable food tray coating options.", "request", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    need = {"id": "food_format", "question": "Which food format is this for?",
            "why_it_matters": "The contact conditions differ.",
            "question_kind": "clarification", "status": "open",
            "options": OPTIONS, "recommendation": RECOMMENDATION}
    tools.update_research_plan("Compare coating options", work_items=[], input_needs=[need])
    # Absence is intentional inheritance. No fake input ID or empty options list.
    args = {"input_id": "food_format",
            "decision_context": "The coating comparison remains exploratory; the food format is still open."}
    StudioTools.validate_arguments("ask_researcher", args)
    asked = tools.call("ask_researcher", args)
    assert asked["awaiting_user"]
    saved = store.snapshot(thread)["questions"][-1]
    assert saved["title"] == need["question"]
    assert saved["payload"]["options"] == OPTIONS
    assert saved["payload"]["recommendation"] == RECOMMENDATION


def test_complete_direct_factual_card_matches_the_runtime(tmp_path):
    store = StudioStore(tmp_path / "direct-card.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Compare reusable food tray coating options.", "request", [])
    store.start(task["id"])
    asked = StudioTools(store, thread, task["id"]).call("ask_researcher", {
        "question_kind": "clarification", "question": "Which food format is this for?",
        "why_it_matters": "The contact conditions differ.", "options": OPTIONS,
        "recommendation": RECOMMENDATION,
    })
    assert asked["awaiting_user"] and len(asked["options"]) == 2
