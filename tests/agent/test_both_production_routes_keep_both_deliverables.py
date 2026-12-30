"""A dual-route design request must not become synthesis-only by word order."""
import pytest

from studio import pipeline, turn_steps
from runtime.studio_store import StudioStore


PROMPT = ("Help me design a research-only antimicrobial peptide coating for reusable plastic trays. "
          "Compare a small batch of new peptide candidates and develop both chemical synthesis "
          "and recombinant production options with me. I would like a clear English report, "
          "diagrams and downloadable design files at the end.")


@pytest.mark.parametrize("text,route", [
    (PROMPT, "both routes"),
    ("Both production routes", "both routes"),
    ("Please move on to the chemical and recombinant production designs for the selected panel.", "both routes"),
    ("Develop chemical synthesis and recombinant production options.", "both routes"),
    ("Develop both chemical synthesis and recombinant production designs for later review.", "both routes"),
    ("重组和化学合成都走", "both routes"),
    ("重组和化学都走", "both routes"),
    ("Generate a first small batch and develop both chemical synthesis and recombinant production.", "both routes"),
    ("Do not develop both chemical synthesis and recombinant expression yet.", ""),
    ("Compare chemical synthesis and recombinant production without choosing yet", ""),
    ("Compare both chemical synthesis and recombinant expression", ""),
    ("Chemical synthesis first, recombinant expression as backup", "chemical synthesis"),
    ("重组表达优先，化学合成备选", "重组表达"),
    ("Go recombinant, not chemical synthesis", "recombinant expression"),
    ("Develop a small candidate panel for chemical synthesis and a report. Recombinant expression is outside this project.", "chemical synthesis"),
    ("Develop recombinant expression and a report. Chemical synthesis is not needed.", "recombinant expression"),
    ("Chemical synthesis without recombinant expression", "chemical synthesis"),
])
def test_requested_pair_comparison_and_priority_are_distinct(text, route):
    snapshot = {"messages": [{"role": "user", "text": text}]}
    assert pipeline._the_route_they_chose(snapshot) == route
    assert pipeline.the_route_is_the_researchers(snapshot) == bool(route)


def test_later_single_route_choice_replaces_the_requested_pair():
    snapshot = {"messages": [{"role": "user", "text": PROMPT},
                             {"role": "user", "text": "Use chemical synthesis only."}]}
    assert pipeline._the_route_they_chose(snapshot) == "chemical synthesis"


@pytest.mark.parametrize("prompt", [PROMPT, "Develop recombinant expression."])
def test_sequence_free_production_review_does_not_complete_the_construct(prompt):
    snapshot = {"messages": [{"role": "user", "text": prompt}],
                "research_items": [{"id": "concept", "kind": "construct", "has_sequence": False}]}
    assert not pipeline.a_construct_exists(snapshot)
    stage = next(s for s in pipeline.stage_status(snapshot) if s["key"] == "production")
    assert not stage["done"]


def test_later_typed_choice_replaces_a_saved_dual_route_card():
    snapshot = {"questions": [{"status": "answered", "response": "Both production routes",
        "payload": {"input_id": "stage:production:batch", "source_message_id": "answer"}}],
        "messages": [{"id": "answer", "role": "user", "text": "Both production routes"},
                     {"id": "revision", "role": "user", "text": "Use chemical synthesis only."}]}
    assert pipeline._the_route_they_chose(snapshot) == "chemical synthesis"


@pytest.mark.parametrize("construct,order", [(False, False), (True, False), (False, True), (True, True)])
def test_dual_route_production_stage_requires_both_outputs(monkeypatch, construct, order):
    snapshot = {"messages": [{"role": "user", "text": PROMPT}]}
    monkeypatch.setattr(pipeline, "a_construct_exists", lambda *args: construct)
    events = [{"kind": "tool.completed", "data": {"name": "synthesis_order_form"}}] if order else []
    stage = next(s for s in pipeline.stage_status(snapshot, events) if s["key"] == "production")
    assert stage["done"] == (construct and order)
    if not stage["done"]:
        assert "both" in stage["open_because_en"]


def test_approved_dual_route_brief_keeps_map_and_order_in_bounded_steps(tmp_path):
    store = StudioStore(tmp_path / "dual.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, PROMPT, "start", [])
    store.start(task["id"])
    question = store.ask_question(tid, task["id"], "Run the initial batch?", "Begin the comparison.",
        [{"label": "Proceed", "description": "Use this brief."}], question_kind="decision",
        design_brief={"batch_size": 16, "length_range": [12, 24],
                      "deliverables": ["candidates", "evaluation", "interactive_map", "illustrated_report"]})
    following, _ = store.submit(tid, "Proceed", "approve", [], question["id"])
    snapshot = store.snapshot(tid)
    approved = pipeline.outputs_the_researcher_approved(snapshot)
    assert {"interactive_map", "production_order"} <= approved
    scope = turn_steps.initialize(store, tid, following["id"], snapshot)
    assert scope["outputs"] == ["evaluation", "generation"]
    assert {"interactive_map", "production_order"} <= set(scope["project_outputs"])
