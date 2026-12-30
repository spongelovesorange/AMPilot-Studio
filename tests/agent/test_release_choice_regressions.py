import hashlib

import pytest

from runtime.studio_store import StudioStore
from studio import turn_steps
from studio.agent import context_messages
from studio.candidates import chosen_candidate_rows
from studio.pipeline import outputs_on_the_menu, outputs_the_researcher_approved
from studio.reports import _synthesis_order_section
from studio.tools import StudioTools
from amp.bench.synthesis_order import synthesis_order, sequence_annotations


def test_typed_comparison_does_not_owe_the_whole_unfinished_project(tmp_path):
    from studio.agent import missing_declared_outputs
    store, tid, old = research(tmp_path)
    q = store.ask_question(tid, old, "Use this scope?", "Review the deliverables.",
        [{"label": "Continue", "description": "Use the proposed scope."},
         {"label": "Revise", "description": "Change the scope."}],
        question_kind="decision", design_brief={"batch_size": 4, "length_range": [12, 20],
                      "deliverables": ["candidates", "evaluation", "interactive_map", "illustrated_report"]})
    confirmed, _ = store.submit(tid, "Continue", "confirm", [], q["id"])
    store.start(confirmed["id"])
    for kind in ("generation", "evaluation"):
        store.save_item(tid, confirmed["id"], kind, "Saved batch", "Saved", {})
    task, _ = store.submit(tid, "Compare chemical synthesis with His6-SUMO expression for this pair.",
                           "typed-comparison", [])
    store.start(task["id"])
    scope = turn_steps.initialize(store, tid, task["id"], store.snapshot(tid))
    assert scope["key"] == "choose_step"
    assert {"interactive_map", "illustrated_report"} <= set(scope["project_outputs"])
    tools = StudioTools(store, tid, task["id"])
    tools.update_research_plan(objective="Compare production routes", required_outputs=[],
        work_items=[{"id": "report", "title": "Save the illustrated report later",
                     "status": "planned", "scope": "ongoing"}])
    snapshot = store.snapshot(tid)
    assert snapshot["plan"]["required_outputs"] == []
    assert not missing_declared_outputs(snapshot)
    assert not turn_steps.delivered(snapshot, scope)
    # A later actual output still owns the turn, rather than unlocking all stages.
    fixed = turn_steps.claim(store, tid, task["id"], "assemble_research_report")
    assert fixed["outputs"] == ["illustrated_report"]
    assert "design_expression_insert" in turn_steps.withheld_tools(["design_expression_insert"], fixed)
    assert turn_steps.incomplete_instruction(store.snapshot(tid), fixed)
    store.finish(tid, task["id"], "failed", "Interrupted before report save")
    retry, _ = store.retry(tid, task["id"], "retry-report")
    resumed = turn_steps.initialize(store, tid, retry["id"], store.snapshot(tid))
    assert resumed["outputs"] == ["illustrated_report"]
    assert resumed["baseline"] == fixed["baseline"]


def research(tmp_path, text="Compare four peptides and save a report."):
    store = StudioStore(tmp_path / "release.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, text, "initial", [])
    store.start(task["id"])
    return store, tid, task["id"]


def test_catalog_choice_does_not_promise_an_unavailable_insert_input(tmp_path):
    store, tid, task = research(tmp_path, "Plan recombinant production of a published reference peptide.")
    tools = StudioTools(store, tid, task)
    with pytest.raises(ValueError, match="catalog-to-sequence"):
        tools.ask_researcher("How do you want to provide the peptide sequence?", "The insert needs an exact sequence.",
            [{"label": "Upload FASTA", "description": "Supply the exact sequence file."},
             {"label": "Use the catalog record", "description": "Build from AMPILOT-04184."}],
            recommendation="Use the catalog record to save time.")
    assert not store.snapshot(tid)["questions"]
    tools.ask_researcher("How should we handle the missing sequence?", "The insert needs an exact sequence.",
        [{"label": "Upload FASTA", "description": "Supply the exact sequence file."},
         {"label": "Reference-only planning", "description": "Use catalog evidence without constructing an insert."}],
        recommendation="Keep reference-only planning until the exact sequence is available.")
    assert len(store.snapshot(tid)["questions"]) == 1


def test_catalog_literature_comparison_remains_available():
    from studio.choice_capabilities import validate_catalog_choices
    validate_catalog_choices("Which sequence evidence should I compare?", "Sets the literature scope.",
        [{"label": "Use the catalog record", "description": "Compare the reported measurements."}])


def test_replacement_choice_can_regenerate_and_old_batch_does_not_deliver_it(tmp_path):
    store, tid, old = research(tmp_path)
    for kind in ("generation", "evaluation"):
        store.save_item(tid, old, kind, "Old batch", "Saved", {})
    q = store.ask_question(tid, old, "Which batch?", "Choose the next comparison.",
        [{"label": "Generate four replacements", "description": "Keep the original batch in history."},
         {"label": "Keep the current four", "description": "Continue with the saved batch."}],
        question_kind="decision", design_brief={"batch_size": 4, "length_range": [12, 20],
                      "deliverables": ["candidates", "evaluation", "illustrated_report"]})
    task, _ = store.submit(tid, q["options"][0]["label"], "replacement", [], q["id"])
    store.start(task["id"])
    scope = turn_steps.initialize(store, tid, task["id"], store.snapshot(tid))
    assert scope["key"] == "choose_step"
    scope = turn_steps.claim(store, tid, task["id"], "prepare_candidates")
    assert scope["outputs"] == ["evaluation", "generation"]
    assert not turn_steps.delivered(store.snapshot(tid), scope)
    store.save_item(tid, task["id"], "generation", "Replacement batch", "Saved", {})
    assert not turn_steps.delivered(store.snapshot(tid), scope)
    store.save_item(tid, task["id"], "evaluation", "Replacement evaluation", "Saved", {})
    assert turn_steps.delivered(store.snapshot(tid), scope)
    store.finish(tid, task["id"], "failed", "Interrupted after saving")
    retry, _ = store.retry(tid, task["id"], "retry")
    resumed = turn_steps.initialize(store, tid, retry["id"], store.snapshot(tid))
    assert turn_steps.delivered(store.snapshot(tid), resumed)


def test_reference_only_choice_narrows_both_menu_and_completion_contract(tmp_path):
    store, tid, old = research(tmp_path, "Plan recombinant production with a plasmid map and report.")
    q = store.ask_question(tid, old, "How should we resolve the missing input?", "The exact peptide file is missing.",
        [{"label": "Provide the exact peptide file", "description": "Design an insert-bearing construct."},
         {"label": "Keep the map reference-only", "description": "Reduce scope to the existing reference backbone."}],
        question_kind="decision", design_brief={"batch_size": 1, "length_range": [23, 23],
                      "deliverables": ["interactive_map", "illustrated_report"]})
    task, _ = store.submit(tid, q["options"][1]["label"], "reference", [], q["id"])
    store.start(task["id"])
    snapshot = store.snapshot(tid)
    assert outputs_the_researcher_approved(snapshot) == {"illustrated_report"}
    assert "interactive_map" not in outputs_on_the_menu(snapshot, task["id"])
    scope = turn_steps.initialize(store, tid, task["id"], snapshot)
    assert scope["outputs"] == ["illustrated_report"]
    tools = StudioTools(store, tid, task["id"])
    plan = tools.update_research_plan(objective="Reference-only planning", required_outputs=["interactive_map", "illustrated_report"])
    assert store.item(tid, plan["id"])["payload"]["required_outputs"] == ["illustrated_report"]
    store.submit(tid, "Now design the insert-bearing construct.", "reopen", [])
    assert "interactive_map" in outputs_the_researcher_approved(store.snapshot(tid))


def test_expression_request_cannot_emit_a_synthesis_order(tmp_path):
    store, tid, task = research(tmp_path, "Plan recombinant production in E. coli for a materials study.")
    store.emit(tid, task, "turn.step_scope", {"key": "choose_step", "outputs": ["production_order", "interactive_map"], "project_outputs": ["interactive_map"]})
    with pytest.raises(ValueError, match="researcher chose expression"):
        StudioTools(store, tid, task).call("synthesis_order_form", {"length": 23, "cysteines": 0})
    assert turn_steps.scope_for(store.snapshot(tid), task)["key"] == "choose_step"
    assert not store.snapshot(tid)["milestones"]


def test_explicit_two_route_handoff_keeps_the_chemical_arm(tmp_path):
    store, tid, task = research(tmp_path, "Compare recombinant expression and chemical synthesis; prepare both handoffs.")
    result = StudioTools(store, tid, task).synthesis_order_form(length=23, cysteines=0)
    assert result["route"]["route"] == "chemical_synthesis"


@pytest.mark.parametrize("role,text,expected", [
    ("assistant", "Keep the map reference-only", False),
    ("user", "Do not make the map reference-only", False),
    ("user", "Use the reference-only backbone map", True),
])
def test_map_scope_requires_the_researchers_positive_direction(role, text, expected):
    from studio.request_scope import reference_map_only
    assert reference_map_only({"messages": [{"role": role, "text": text}]}) == expected


def test_saved_amide_form_reaches_order_report_and_mixed_batch(tmp_path):
    seq = "LALTIYKVLKKV"
    row = {"candidate_id": "AMP-abc123-001", "sequence": seq, "c_terminus": "c_terminal_amide"}
    amide = sequence_annotations([row])[0]
    acid = sequence_annotations([{**row, "c_terminus": "free_c_terminus"}])[0]
    assert acid["mass_da"] - amide["mass_da"] == pytest.approx(.99, abs=.011)
    store, tid, task = research(tmp_path, "Use AMP-abc123-001 for chemical synthesis.")
    store.add_attachment(tid, "candidates.csv", "unused", {"format": "csv", "rows": [row]}, "file_batch")
    store.save_item(tid, task, "evaluation", "Evaluated amide", "Saved", {
        "attachment_id": "file_batch", "summary": [{**row, "average_mass_da": 1387.79508,
          "sequence_sha256": hashlib.sha256(seq.encode()).hexdigest()}]})
    chosen = chosen_candidate_rows(store, tid)
    assert chosen[0]["c_terminus"] == "c_terminal_amide"
    spec = synthesis_order(sequences=chosen, researcher_said="C-terminal amide; now free acid?", length=12)
    assert spec.as_dict()["candidates"][0]["mass_da"] == 1387.80
    field = next(f for f in spec.fields if f.key == "termini")
    assert "c_terminal_amide" in field.value_en
    assert "CANNOT" not in field.reference
    report = _synthesis_order_section([row["candidate_id"]], sequences=chosen, length=12)
    assert "1387.8" in report and "1388.8" not in report
    mixed = sequence_annotations([row, {**row, "c_terminus": "free_c_terminus"}])
    assert mixed[0]["mass_da"] != mixed[1]["mass_da"]


def test_empty_assistant_placeholder_is_not_model_input(tmp_path):
    store, tid, _ = research(tmp_path, "Use the full-length reference and a free C-terminal acid.")
    snapshot = store.snapshot(tid)
    snapshot["messages"].append({"id": "placeholder", "seq": 2, "role": "assistant", "text": "", "status": "running"})
    messages = context_messages(snapshot)
    assert messages[-1]["role"] == "user"
    assert "full-length reference" in messages[-1]["content"]
