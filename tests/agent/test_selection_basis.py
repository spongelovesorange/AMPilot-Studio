"""A chosen candidate has to be chosen on evidence that can order candidates.

Telling the agent not to rank by an unrankable number did not hold. A live report
stated that the hemolysis model's held-out R^2 was -0.0167 and could not rank these
candidates, then named its lead candidate because its HC50/MIC was "the highest in
the batch (1.631)". The hedge was present; the reasoning was unchanged. The basis is
a field now. The basis that cannot carry a choice is not refused -- refusing it cost a
researcher the document they asked for -- but recorded as unsupported, with the objection
carried at the top of the saved report.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools

MODELS = {"models": [
    {"model_name": "mic_random_forest_baseline", "task": "target-aware MIC regression baseline",
     "gate_passed": False, "metrics": {"r2": 0.2562, "mae": 21.16}},
    {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression baseline",
     "gate_passed": False, "metrics": {"r2": -0.0167, "mae": 17.05}},
    {"model_name": "cytotoxicity_ic50_random_forest", "task": "mammalian cytotoxicity IC50 regression",
     "gate_passed": False, "metrics": {"r2": 0.161, "mae": 52.9}},
]}


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / "basis.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Pick one.", "basis-client", [])
    store.start(task["id"])
    return store, thread, task["id"]


def evaluation(store, thread, task, models=MODELS):
    return store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "2 candidates",
                           {"model_readiness": models, "summary": [], "candidates": []})["id"]


def report(tools, dispositions, evaluation_id):
    return tools.validate_report_dependencies(title="Draft", sections=[{"heading": "H", "content": "C"}],
                                              evaluation_id=evaluation_id,
                                              candidate_dispositions=dispositions)


def test_a_selected_candidate_needs_a_stated_basis(workspace):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    with pytest.raises(ValueError, match="needs a basis"):
        report(StudioTools(store, thread, task),
               [{"candidate_id": "AMP-001", "status": "selected", "reason": "Widest margin."}], item)


def test_a_choice_resting_on_an_unrankable_endpoint_is_recorded_as_unsupported_not_refused(workspace):
    """Refusing this cost a researcher the document they had asked for.

    They wanted something to send a supervisor and to order peptides with. The turn ran
    five minutes, the model could not restate the basis, and it stopped with the report
    existing only in a chat bubble. The refusal never changed which candidates were
    chosen -- it asked for a relabel -- while the interface had spent three turns
    headlining the very number it then rejected.
    """
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    dispositions = [{"candidate_id": "AMP-001", "status": "selected",
                     "reason": "Highest HC50/MIC in the batch (1.631).", "basis": "endpoint_hc50"}]
    notice = report(StudioTools(store, thread, task), dispositions, item)
    assert notice is not None
    # Not laundered: the claim that a model ranked these is withdrawn on the record.
    assert dispositions[0]["basis"] == "endpoint_model_could_not_rank"


def test_the_objection_names_the_model_and_travels_with_the_document(workspace):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    notice = report(StudioTools(store, thread, task),
                    [{"candidate_id": "AMP-001", "status": "selected", "reason": "Best ratio.",
                      "basis": "endpoint_hc50"}], item)
    assert "read this first" in notice["heading"].lower()
    assert "hc50_random_forest_baseline" in notice["content"]
    assert "-0.0167" in notice["content"]
    assert "AMP-001" in notice["content"]
    assert "cannot order unseen peptides" in notice["content"]
    # The candidates are not withdrawn; only the claim that this number supports them.
    assert "the candidates stand" in notice["content"]


def test_a_basis_that_can_rank_produces_no_objection(workspace):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    assert report(StudioTools(store, thread, task),
                  [{"candidate_id": "AMP-001", "status": "selected", "reason": "Net charge and length.",
                    "basis": "computed_property"}], item) is None


def test_the_objection_is_written_in_the_language_the_report_is_in(workspace):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    tools = StudioTools(store, thread, task)
    notice = tools.validate_report_dependencies(
        title="草稿", sections=[{"heading": "候选与依据", "content": "内容"}], evaluation_id=item,
        candidate_dispositions=[{"candidate_id": "AMP-001", "status": "selected",
                                 "reason": "批内比值最高。", "basis": "endpoint_hc50"}])
    assert "请先读这一条" in notice["heading"]
    assert "无法对未见过的肽排序" in notice["content"]
    assert "不成立" in notice["content"]


@pytest.mark.parametrize("basis", ["measured", "composition", "computed_property", "endpoint_mic",
                                   "endpoint_ic50", "literature_or_reference", "researcher_choice",
                                   "diversity_or_control"])
def test_any_basis_that_carries_information_is_accepted(workspace, basis):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    report(StudioTools(store, thread, task),
           [{"candidate_id": "AMP-001", "status": "selected", "reason": "Stated axis.", "basis": basis}], item)


def test_an_endpoint_whose_model_can_rank_is_a_legitimate_basis(workspace):
    """The rule is the held-out score, not a ban on endpoint models. MIC (0.256) and
    IC50 (0.161) are above zero and may carry a choice; HC50 at -0.0167 may not."""
    store, thread, task = workspace
    usable = {"models": [dict(m, metrics=dict(m["metrics"], r2=0.42)) if m["model_name"].startswith("hc50") else m
                         for m in MODELS["models"]]}
    item = evaluation(store, thread, task, usable)
    report(StudioTools(store, thread, task),
           [{"candidate_id": "AMP-001", "status": "selected", "reason": "Widest predicted margin.",
             "basis": "endpoint_hc50"}], item)


def test_candidates_that_were_not_selected_need_no_basis(workspace):
    store, thread, task = workspace
    item = evaluation(store, thread, task)
    report(StudioTools(store, thread, task),
           [{"candidate_id": "AMP-002", "status": "not_selected", "reason": "Negative net charge."},
            {"candidate_id": "AMP-003", "status": "deferred", "reason": "Kept for a later round."}], item)
