"""Hemolysis had become the endpoint nobody could check.

The local HC50 baseline orders unseen peptides at a rank correlation of 0.19, under
the 0.25 the screen requires, so a researcher who said "low hemolysis before mouse
work" got back not_assessable. HemoPI2, published by another group, reaches 0.42 on
peptides absent from both of its released datasets, so the requirement became a
question about the candidates again. These cover the two things that has to get
right: the better-ranking model is the one whose number is used, and a program that
is missing or refuses a sequence never turns into a quiet estimate.
"""
import pytest
from amp.tools.hemopi2_adapter import hemopi2_configured, predict_hc50
from studio.screening import (endpoint_readings, model_quality,
                                       orderable_endpoints, screening_profile)
from tests.agent.test_constraint_screening import evaluation_payload, prediction

installed = pytest.mark.skipif(not hemopi2_configured()["enabled"],
                               reason="the vendored HemoPI2 program is not installed here")

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"


def with_external_hc50(payload, value=1.312, rho=0.4226):
    """Add the external program's HC50 beside the local baseline's, as a run does."""
    for candidate in payload["candidates"]:
        candidate["predictions"].append(
            prediction("hemopi2_hc50_external", "hemolysis HC50 regression (external program HemoPI2 2.0)",
                       {"hc50_uM": value}, metrics={"spearman": rho, "r2": -0.0253}))
        for existing in candidate["predictions"]:
            if existing["model_name"] == "hc50_random_forest_baseline":
                existing["metrics"] = {"spearman": 0.1928, "r2": -0.0167}
    payload["model_readiness"]["models"].append(
        {"model_name": "hemopi2_hc50_external",
         "task": "hemolysis HC50 regression (external program HemoPI2 2.0)",
         "gate_passed": False, "blockers": ["requires_independent_revalidation", "low_r2"],
         "metrics": {"spearman": rho, "r2": -0.0253, "mae": 89.4565}, "train_size": 1540})
    return payload


def test_the_endpoint_is_read_from_whichever_model_ranks_better():
    payload = with_external_hc50(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])]))
    reading = endpoint_readings(payload["candidates"][0])["hc50_um"]
    assert reading["model_name"] == "hemopi2_hc50_external" and reading["value"] == 1.312
    # The one that lost is kept beside it, not dropped: disagreement is informative.
    assert reading["other_models"][0]["model_name"] == "hc50_random_forest_baseline"
    assert reading["other_models"][0]["value"] == 21.68


def test_registry_order_does_not_decide_which_model_is_used():
    payload = with_external_hc50(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])]))
    payload["candidates"][0]["predictions"].reverse()
    payload["model_readiness"]["models"].reverse()
    assert endpoint_readings(payload["candidates"][0])["hc50_um"]["model_name"] == "hemopi2_hc50_external"
    assert model_quality(payload)["hc50"]["model_name"] == "hemopi2_hc50_external"


def test_a_worse_external_model_does_not_displace_the_local_one():
    payload = with_external_hc50(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])]), rho=0.05)
    assert endpoint_readings(payload["candidates"][0])["hc50_um"]["model_name"] == "hc50_random_forest_baseline"


def test_a_hemolysis_requirement_becomes_checkable_again():
    without = screening_profile(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])]))
    assert without["model_quality"]["hc50"]["ranks_candidates"] is False
    assert "hc50" not in orderable_endpoints(without["model_quality"])

    with_it = screening_profile(with_external_hc50(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])])))
    assert with_it["model_quality"]["hc50"]["ranks_candidates"] is True
    assert "hc50" in orderable_endpoints(with_it["model_quality"])
    # Orderable is not validated, and the profile still has to say so.
    assert "independent revalidation" in with_it["interpretation"]
    assert "not assay values" in with_it["interpretation"]


def test_a_sequence_the_program_cannot_take_is_reported_not_estimated():
    result = predict_hc50(["GG", "XZ!!", "A" * 200])
    assert result["values"] == {}
    assert len(result["receipt"]["skipped"]) == 3
    assert result["receipt"]["license"] == "GPL-3.0" and result["receipt"]["invocation"] == "subprocess"


def test_a_missing_program_removes_the_endpoint_rather_than_guessing(monkeypatch):
    import amp.tools.hemopi2_adapter as adapter
    monkeypatch.setattr(adapter, "hemopi2_configured",
                        lambda: {**hemopi2_configured(), "enabled": False})
    # A sequence no earlier run can have cached, so nothing but the program itself
    # could answer for it.
    result = adapter.predict_hc50(["WIKRDEFGHIKLMNPQ"])
    assert result["values"] == {} and result["receipt"]["status"] == "unavailable"
    assert "not present" in result["receipt"]["reason"]

    from amp.tools import predictors
    monkeypatch.setattr(predictors, "_external_available", lambda name: False)
    names = [row["model_name"] for row in predictors.predict_candidate({"candidate_id": "T", "sequence": MELITTIN})]
    assert "hemopi2_hc50_external" not in names


@installed
def test_the_program_runs_and_ranks_a_known_lytic_peptide_below_a_known_safe_one():
    safe = "AKALKNKAKALKNKA"
    values = predict_hc50([MELITTIN, safe])["values"]
    assert values[MELITTIN] < values[safe]
    # Melittin lyses red cells at single-digit uM; a model that puts it in the
    # hundreds is not usable for this question at all.
    assert values[MELITTIN] < 10


@installed
def test_the_run_is_recorded_with_the_program_that_produced_it():
    from amp.tools.predictors import predict_candidate, prewarm_external_models
    receipts = prewarm_external_models([MELITTIN])
    assert receipts["hemopi2_hc50_external"]["status"] == "ok"
    row = next(r for r in predict_candidate({"candidate_id": "T", "sequence": MELITTIN})
               if r["model_name"] == "hemopi2_hc50_external")
    assert row["external_program"]["license"] == "GPL-3.0"
    assert "subprocess" in row["external_program"]["invocation"]
    assert row["value"]["hc50_uM"] < 10 and "external program" in row["warning"]


def test_the_screen_describes_the_model_that_actually_produced_the_numbers():
    """A live run reported the hemolysis side as rankable while the numbers were not its.

    HemoPI2 failed under the service's PATH, so every HC50 in the table came from the
    0.19 baseline -- but the model card was still in the registry, so the screen quoted
    its 0.42 and called the endpoint rankable. A gate resting on that would have been a
    statement about a model that never ran.
    """
    payload = with_external_hc50(evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])]))
    for candidate in payload["candidates"]:
        candidate["predictions"] = [p for p in candidate["predictions"]
                                    if p["model_name"] != "hemopi2_hc50_external"]
    quality = model_quality(payload)
    assert quality["hc50"]["model_name"] == "hc50_random_forest_baseline"
    assert quality["hc50"]["ranks_candidates"] is False
    assert "hc50" not in orderable_endpoints(quality)


def test_an_endpoint_no_model_answered_is_left_out_rather_than_described():
    payload = evaluation_payload([("AMP-009", 52.23, 21.68, 16, 3.55, [])])
    for candidate in payload["candidates"]:
        candidate["predictions"] = [p for p in candidate["predictions"]
                                    if p["model_name"] != "hc50_random_forest_baseline"]
    assert "hc50" not in model_quality(payload)


def test_a_batch_level_count_can_be_checked_by_the_reviewer(tmp_path):
    """The answer reviewer saw only the candidates a draft named, so "7 of 12 pass"
    was unverifiable and got cut down to the few rows it could see."""
    from runtime.studio_store import StudioStore
    from studio.claim_review import review_context
    store = StudioStore(tmp_path / "review.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "screen", "client-abc12345", [])
    store.start(task["id"])
    payload = with_external_hc50(evaluation_payload(
        [(f"AMP-abcdef-{n:03d}", 20.0 + n, 30.0 + n, 16, 3.5, []) for n in range(1, 13)]))
    payload["screening"] = screening_profile(payload)
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "12 candidates", payload)

    context = review_context(store, thread, "chat_answer",
                             {"content": "7 of 12 candidates clear the threshold."})
    evidence = context["evaluation_evidence"][0]
    assert evidence["evaluated_candidate_count"] == 12
    assert evidence["screening"]["rows_total"] == 12 and len(evidence["screening"]["rows"]) == 12
    assert evidence["screening"]["model_quality"]["hc50"]["model_name"] == "hemopi2_hc50_external"
