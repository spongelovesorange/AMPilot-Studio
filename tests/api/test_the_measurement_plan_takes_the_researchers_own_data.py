"""The one published endpoint that takes a researcher's own measurements as input.

Every other route at /api/v1 computes something about a sequence. This one answers the
question a database cannot: a catalogue says a peptide is good, and you are in a different
laboratory with a different strain, medium and inoculum. Give it the readings you already
have -- including the ones where the assay reached its top dose without an answer -- and it
returns a distribution per candidate, an explicit "not established" where the evidence does
not reach a call, and which measurement would settle the most.

What a pass establishes, beyond the route being up:

  * A bound is a bound. A reading given as ">64" must not move the posterior the way "=64"
    does, and the difference has to be in the direction a bound implies.
  * A candidate the evidence cannot place is returned as undetermined rather than rounded to
    a call.
  * The response says which study basis produced the predictions and which produced the
    next-measurement suggestions, because they are deliberately different.
  * The limits travel with the numbers, including the one that matters most: a reference
    reading cannot improve a ranking.
  * It is deterministic. The same request twice is the same plan.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend import server

PLAN = "/api/v1/measurements/plan"


@pytest.fixture(scope="module")
def client():
    return TestClient(server.app)


@pytest.fixture(scope="module")
def installed(client):
    response = client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "Staphylococcus aureus"}]})
    if response.status_code == 503:
        pytest.skip("the measurement model is not installed in this environment")
    assert response.status_code == 200, response.text
    return True


def request(client, **overrides):
    body = {
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "Staphylococcus aureus"},
                       {"sequence": "FLPIIGKLLSGLL", "organism": "Staphylococcus aureus"},
                       {"sequence": "GIGKFLHSAKKFGKAFVGEIMNS", "organism": "Staphylococcus aureus"}],
        "reference_measurements": [
            {"sequence": "GLFDIIKKIAESF", "organism": "Staphylococcus aureus",
             "value_um": 16.0, "qualifier": "="}],
        "decision": "threshold", "threshold_um": 8.0, "budget": 1,
    }
    body.update(overrides)
    response = client.post(PLAN, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_index_lists_it_as_a_thing_the_api_computes(client):
    payload = client.get("/api/v1").json()
    key = f"POST {PLAN}"
    assert key in payload["computes"]
    assert "your own readings" in payload["computes"][key]


def test_a_plan_carries_a_distribution_a_call_and_its_limits(client, installed):
    payload = request(client)
    assert payload["schema"] == "amp_measurement_plan_v1"
    assert payload["context_scope"]["not_explicitly_encoded"] == [
        "strain", "culture_medium", "salt_concentration"]
    assert "not a validated MIC" in payload["context_scope"]["interpretation"]
    assert len(payload["candidates"]) == 3
    for row in payload["candidates"]:
        assert row["predicted_mic_um"] > 0
        assert row["predictive_sd_log2"] > 0
        low, high = row["central_68_percent_um"]
        assert low < row["predicted_mic_um"] < high
        assert 0.0 <= row["probability_at_or_below_threshold"] <= 1.0
        assert isinstance(row["determined"], bool)
        # A candidate that is not determined is never also called active.
        assert not (row["called_active"] and not row["determined"])
    assert payload["study_state"]["reference_readings_used"] == 1
    assert payload["limits"]
    assert any("cannot improve a ranking" in limit for limit in payload["limits"])
    assert any("truncated" in limit for limit in payload["limits"])


def test_the_two_study_bases_are_named_rather_than_blended(client, installed):
    payload = request(client)
    model = payload["model"]
    assert model["prediction_study_basis_dimension"] == 1
    assert model["planning_study_basis_dimension"] == 3
    assert "withdrawn comparison" in model["why_two"]


def test_a_bound_moves_the_posterior_differently_from_a_value(client, installed):
    """">64 uM" says the peptide did not work up to 64. It is not a reading of 64."""
    value = request(client, reference_measurements=[
        {"sequence": "GLFDIIKKIAESF", "organism": "Staphylococcus aureus",
         "value_um": 64.0, "qualifier": "="}])
    bound = request(client, reference_measurements=[
        {"sequence": "GLFDIIKKIAESF", "organism": "Staphylococcus aureus",
         "value_um": 64.0, "qualifier": ">"}])
    as_value = value["study_state"]["study_offset_log2"]
    as_bound = bound["study_state"]["study_offset_log2"]
    assert as_value != as_bound, "a bound and a value produced the same adaptation"
    # "Above 64" is weaker evidence in the same direction as "64", never stronger.
    assert abs(as_bound) <= abs(as_value) + 1e-9 or (as_bound > as_value > 0)
    # And the bound is less informative, so the remaining uncertainty is no smaller.
    assert (bound["study_state"]["study_offset_sd_log2"]
            >= value["study_state"]["study_offset_sd_log2"] - 1e-9)


def test_more_readings_narrow_the_offset_and_settle_more_candidates(client, installed):
    few = request(client, reference_measurements=[
        {"sequence": "GLFDIIKKIAESF", "organism": "Staphylococcus aureus",
         "value_um": 16.0, "qualifier": "="}])
    many = request(client, reference_measurements=[
        {"sequence": "GLFDIIKKIAESF", "organism": "Staphylococcus aureus",
         "value_um": 16.0, "qualifier": "="},
        {"sequence": "RWRWRWRWRW", "organism": "Staphylococcus aureus",
         "value_um": 32.0, "qualifier": "="},
        {"sequence": "AAAAAKKKKWWWW", "organism": "Staphylococcus aureus",
         "value_um": 8.0, "qualifier": "="},
        {"sequence": "ILPWKWPWWPWRR", "organism": "Staphylococcus aureus",
         "value_um": 4.0, "qualifier": "="}])
    assert (many["study_state"]["study_offset_sd_log2"]
            < few["study_state"]["study_offset_sd_log2"]), (
        "four readings left the study offset no better determined than one")
    assert many["study_state"]["reference_readings_used"] == 4


def test_a_next_measurement_says_which_comparisons_it_bears_on(client, installed):
    payload = request(client, budget=2)
    assert len(payload["next_measurements"]) == 2
    first = payload["next_measurements"][0]
    assert 0.0 <= first["retained_after_detection_bound"] <= 1.0
    assert first["bears_on"], "a suggestion with no comparison behind it is a guess"
    assert all(0.0 <= row["still_unsettled"] <= 1.0 for row in first["bears_on"])
    # The two suggestions are different measurements: the second is conditioned on the first.
    assert ({(m["sequence"], m["organism"]) for m in payload["next_measurements"]}
            .__len__() == 2)
    assert first["selection_policy"] == "greedy_mean"
    assert payload["selection_policy"]["status"] == "baseline"


def test_a_ranking_plan_recommends_one_candidate_with_a_margin(client, installed):
    payload = request(client, decision="ranking")
    recommendation = payload["recommendation"]
    assert recommendation["sequence"]
    assert recommendation["margin_over_runner_up_log2"] is not None
    assert "not a confidence interval" in recommendation["note"]
    assert payload["threshold_um"] is None


def test_the_same_request_twice_is_the_same_plan(client, installed):
    assert request(client, budget=2) == request(client, budget=2)


def test_it_refuses_what_it_cannot_answer(client, installed):
    assert client.post(PLAN, json={"candidates": []}).status_code == 400
    assert client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "x"}],
        "decision": "whatever"}).status_code == 400
    assert client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "x"}],
        "decision": "threshold", "threshold_um": 0}).status_code == 400
    assert client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "x"}],
        "reference_measurements": [{"sequence": "KRWWKWWRRWKK", "organism": "x",
                                    "value_um": 8.0, "qualifier": "~"}]}).status_code == 400
    # A reading with no value at all is not a reading.
    assert client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "x"}],
        "reference_measurements": [{"sequence": "KRWWKWWRRWKK", "organism": "x"}]
    }).status_code == 400
    # Not an amino-acid sequence.
    assert client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWZZ", "organism": "x"}]}).status_code == 400


def test_every_number_comes_back_as_a_claim_that_says_what_it_is_a_number_of(client, installed):
    """A value matching a value is not a check: the endpoint, unit and subject travel too."""
    payload = request(client)
    claims = payload["claims"]
    assert claims
    kinds = {claim["quantity"] for claim in claims}
    assert {"study_offset", "mic", "mic_interval", "probability"} <= kinds
    for claim in claims:
        assert claim["statement"] and claim["statement_zh"]
        assert claim["scope"]
        assert claim["unit"] in ("uM", "probability", "log2_uM", "fraction", "percent")
        if claim["quantity"] == "mic":
            assert claim["endpoint"] == "mic" and claim["target"]
            assert f"{claim['value']:g}" in claim["statement"]
        if claim["quantity"] == "probability":
            assert claim["conditions"]["threshold_um"] == 8.0
            assert claim["endpoint"] == "decision", (
                "a probability filed under the MIC endpoint is a probability that reads as a "
                "concentration")
    # One claim per candidate per quantity, so nothing is dropped on the way out.
    mics = [claim for claim in claims if claim["quantity"] == "mic"]
    assert len(mics) == len(payload["candidates"])


def test_a_caller_with_no_account_can_use_it(client, installed):
    """The whole point of /api/v1: no cookie, no client header, no session."""
    response = client.post(PLAN, json={
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "Escherichia coli"}]},
        headers={})
    assert response.status_code == 200


def test_experimental_selection_requires_explicit_request(client, installed):
    payload = request(client, selection_policy="target_contrast_weighted")
    assert payload["selection_policy"]["status"] == "experimental"
    assert all(row["selection_policy"] == "target_contrast_weighted" for row in payload["next_measurements"])
    invalid = client.post(PLAN, json={"candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "Staphylococcus aureus"}], "selection_policy": "invented"})
    assert invalid.status_code == 422
