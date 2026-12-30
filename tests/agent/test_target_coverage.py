"""A run says what its MIC number is an estimate of, and what it measured and turned down.

Asking for Pseudomonas aeruginosa and being handed a Gram-negative class estimate is the
right behaviour -- the species model was measured against the pooled model on its own
held-out split and did not beat it. Reporting only the number, or only the model's name,
leaves a reader to assume nobody tried the model they asked for. Both halves travel with
the batch.
"""
import json
from pathlib import Path

import pytest
from amp.tools.predictors import predict_candidate
from studio.screening import (endpoint_readings, organism_model_decisions,
                                       screening_profile, target_coverage)

SEQUENCE = "KWKLFKKIGAVLKVLTTG"


def batch(context):
    predictions = predict_candidate({"candidate_id": "C1", "sequence": SEQUENCE},
                                    {"application": context})
    return {"research_context": context, "summary": [{"candidate_id": "C1", "length": 18}],
            "candidates": [{"candidate_id": "C1", "predictions": predictions}]}


def test_every_measured_target_is_recorded_whether_or_not_it_is_served(trained_models):
    """A target that was measured and turned down is a result, not an absence."""
    decisions = organism_model_decisions()
    assert decisions, "the training run's decisions are part of the deployment"
    served = {row["target"] for row in decisions if row["served"]}
    refused = {row["target"] for row in decisions if not row["served"]}
    assert "acinetobacter baumannii" in refused and "escherichia coli" in served
    # Re-measured over varying splits on 2026-10-14, these two joined the served set.
    assert {"staphylococcus aureus", "gram_positive"} <= served
    for row in decisions:
        measurement = row["measurement"]
        low, high = measurement["gain_ci95"]
        positive = int(str(measurement["splits_positive"]).split("/")[0])
        # The rule and the record agree: the interval excludes zero AND at least 14 of the 16
        # splits are positive. A mean interval alone is too permissive on a small endpoint.
        qualifies = low > 0 and positive >= 14
        assert row["served"] == qualifies, row["target"]
        assert measurement["held_out_readings"] > 0 and low <= high


def test_a_request_for_an_unserved_organism_is_answered_and_explained(trained_models):
    coverage = target_coverage(batch("我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。"))
    assert [row["target"] for row in coverage["requested"]] == ["pseudomonas aeruginosa"]
    assert coverage["requested"][0]["served_by_its_own_model"] is False
    # The estimate names what it is of, which is not what was asked about.
    assert coverage["mic_answered_by"]["model_name"] == "mic_gram_negative_random_forest_baseline"
    assert coverage["mic_answered_by"]["target"] == "Gram-negative bacteria"
    # And the reason the narrower model is absent is the measurement, quoted.
    refused = coverage["measured_and_not_served"][0]
    assert refused["target"] == "pseudomonas aeruginosa"
    # Its gain reversed sign on re-measurement and now EXCLUDES zero; it is withheld because
    # only 12 of 16 splits are positive. The explanation shown to the researcher has to say
    # that, not the interval sentence it used to say for every refused target -- which would be
    # a false claim about a number printed on the same screen.
    assert refused["measured_gain_in_rank_correlation"] > 0
    assert refused["gain_ci95"][0] > 0
    assert refused["splits_positive"] == "12/16"
    assert "positive on only 12/16" in refused["why_not_served"]
    assert "did not exclude zero" not in coverage["interpretation"]
    assert "12/16" in coverage["interpretation"]


def test_a_request_for_a_served_organism_says_so_without_a_caveat_it_does_not_need(trained_models):
    coverage = target_coverage(batch("针对肺炎克雷伯菌的静脉用抗菌肽"))
    assert coverage["requested"][0]["served_by_its_own_model"] is True
    assert coverage["mic_answered_by"]["model_name"] == "mic_klebsiella_pneumoniae_random_forest_baseline"
    assert coverage["measured_and_not_served"] == []
    assert "excluded zero" in coverage["interpretation"]


def test_a_request_that_names_no_measured_target_claims_no_coverage(trained_models):
    """Silence is the honest answer where the request named nothing to cover."""
    assert target_coverage(batch("a broad-spectrum peptide for a coating")) is None


def test_the_reading_itself_carries_what_it_is_an_estimate_of(trained_models):
    rows = predict_candidate({"candidate_id": "C1", "sequence": SEQUENCE},
                             {"application": "铜绿假单胞菌"})
    reading = endpoint_readings({"predictions": rows})["mic_um"]
    assert reading["target"] == "Gram-negative bacteria"
    assert "Trained only on MIC measured against Gram-negative bacteria" in reading["target_scope"]


def test_the_batch_carries_it_where_the_agent_and_the_reviewer_read_from(trained_models):
    profile = screening_profile(batch("耐药铜绿假单胞菌，雾化给药"))
    assert profile["target_coverage"]["measured_and_not_served"][0]["target"] == "pseudomonas aeruginosa"
    assert profile["rows"][0]["endpoint_targets"]["mic_um"] == "Gram-negative bacteria"


def test_a_stated_resistance_phenotype_is_declared_unmodelled_rather_than_ignored(trained_models):
    """"Drug-resistant P. aeruginosa" carries two facts. The species picks a model; the
    phenotype picks nothing, and every MIC reading behind the estimate pools susceptible
    and resistant isolates. Saying nothing lets a researcher read the number as being
    about their own MDR isolate."""
    coverage = target_coverage(batch("我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。"))
    phenotype = coverage["resistance_phenotype"]
    assert phenotype["stated_in_the_request"] and phenotype["used_by_any_model"] is False
    # The claim is quantified from the catalogue, not asserted.
    assert 0 < phenotype["catalogue_readings_with_strain"] < phenotype["catalogue_readings"]
    named = phenotype["per_requested_organism"][0]
    assert named["target"] == "pseudomonas aeruginosa" and named["with_strain"] < named["readings"]
    assert "not about a resistant isolate" in phenotype["statement"]


@pytest.mark.parametrize("request_text", [
    "MRSA wound infection", "carbapenem-resistant Klebsiella", "多重耐药鲍曼不动杆菌",
    "XDR P. aeruginosa", "耐甲氧西林金黄色葡萄球菌",
])
def test_the_phenotype_is_recognised_however_the_researcher_writes_it(trained_models, request_text):
    assert (target_coverage(batch(request_text)) or {}).get("resistance_phenotype")


def test_a_request_with_no_phenotype_makes_no_claim_about_one(trained_models):
    coverage = target_coverage(batch("针对铜绿假单胞菌的雾化抗菌肽"))
    assert coverage["resistance_phenotype"] is None
