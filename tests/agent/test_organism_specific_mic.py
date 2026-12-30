"""A MIC against one species is a different question from "the lowest MIC ever recorded".

The pooled model's label is the smallest value any study reported against any organism,
which is why a clinician reading it cannot tell what it refers to. Training on one
species gives a defined label -- but defined is not automatically better, so only the
organisms whose gain survived a paired bootstrap on their own held-out split are served,
and only when the request actually names them.
"""
import pytest
from amp.tools.model_cards import load_predictor_model_cards
from amp.tools.predictors import predict_candidate, _organism_models_for, _scenario_text
from studio.screening import endpoint_readings

SEQUENCE = "KWKLFKKIGAVLKVLTTG"


def mic_rows(scenario):
    return [row for row in predict_candidate({"candidate_id": "T", "sequence": SEQUENCE}, scenario)
            if row.get("prediction_type") == "predicted MIC uM" and "proxy" not in row["model_name"]]


def test_an_organism_model_is_used_only_when_the_request_names_that_organism(trained_models):
    named = [row["model_name"] for row in mic_rows({"application": "CRKP bloodstream infection, Klebsiella pneumoniae"})]
    assert "mic_klebsiella_pneumoniae_random_forest_baseline" in named
    for elsewhere in ({"application": "bloodstream infection"},
                      {"application": "Enterobacter cloacae biofilm"},
                      {"application": "Raoultella planticola"},
                      {}):
        assert all("klebsiella" not in name for name in [r["model_name"] for r in mic_rows(elsewhere)]), elsewhere


def test_the_organism_is_recognised_in_the_researchers_own_language(trained_models):
    named = [row["model_name"] for row in mic_rows({"application": "针对肺炎克雷伯菌的雾化抗菌肽"})]
    assert "mic_klebsiella_pneumoniae_random_forest_baseline" in named


def test_the_reading_comes_from_the_organism_model_and_keeps_the_others_beside_it(trained_models):
    rows = mic_rows({"application": "CRKP bloodstream infection, Klebsiella pneumoniae"})
    reading = endpoint_readings({"predictions": rows})["mic_um"]
    assert reading["model_name"] == "mic_klebsiella_pneumoniae_random_forest_baseline"
    # Its class model and the pooled model both also answer for this target; they stay
    # listed, so a disagreement between the three is visible rather than hidden.
    assert {other["model_name"] for other in reading["other_models"]} == {
        "mic_gram_negative_random_forest_baseline", "mic_random_forest_baseline"}


def test_an_organism_prediction_says_what_it_was_trained_on(trained_models):
    row = next(r for r in mic_rows({"application": "Klebsiella pneumoniae"})
               if r["model_name"].startswith("mic_klebsiella"))
    assert row["target_conditioned"] is True
    assert row["target"] == "Klebsiella pneumoniae"
    assert "Klebsiella pneumoniae" in row["target_scope"]
    # The reason it is served at all travels with it, interval included.
    assert row["pooled_comparison"]["gain_ci95"][0] > 0


def test_only_organisms_whose_measured_gain_excluded_zero_are_served(trained_models):
    """Default serving follows the common rule; retained cards are not automatic serving."""
    cards = load_predictor_model_cards().values()
    for card in cards:
        if not card.get("organism") or card.get("deployment_status") == "research_only":
            continue
        assert card["pooled_comparison"]["gain_ci95"][0] > 0
    candidates = _organism_models_for("staphylococcus epidermidis")
    assert not any(c.get("organism") == "staphylococcus epidermidis" for c in candidates)
    retained = load_predictor_model_cards()["mic_staphylococcus_epidermidis_random_forest_baseline"]
    assert retained["deployment_status"] == "research_only"


def test_the_scenario_text_gathers_every_place_a_target_can_be_stated(trained_models):
    text = _scenario_text({"target_organism": "Acinetobacter"},
                          {"application": "Wound", "constraints": {"targets": "Klebsiella pneumoniae"}})
    assert "klebsiella pneumoniae" in text and "acinetobacter" in text and "wound" in text
    assert _organism_models_for(text)


def test_a_human_cell_line_reading_is_never_trained_on_as_an_antimicrobial_mic(amp_catalog, trained_models):
    """The catalogue's MIC list also holds readings against human cell lines -- "H.
    breast", "H. colon". The precomputed minimum took the smallest number without
    asking which organism it came from, so 86 sequences with no microbial reading at
    all were being trained on as MIC, and another 78 took their label from a cell
    line. They belong to the cytotoxicity endpoint, which had no reproducible data."""
    from amp.tools.organism_classes import organism_class
    from amp.tools.predictor_training import catalog_records
    for name in ("H. breast", "h. colon", "Human lung carcinoma", "H. melanoma"):
        assert organism_class(name) == "human_cell_line", name
    for name in ("Escherichia coli", "M. lysodeikticus", "R. rhodochrous"):
        assert organism_class(name) != "human_cell_line", name

    mic = {row["sequence"] for row in catalog_records("mic_regressor")}
    cytotoxicity = {row["sequence"] for row in catalog_records("cytotoxicity_ic50_regressor")}
    assert cytotoxicity, "the cell-line readings are the only reproducible cytotoxicity data here"
    # The two endpoints may share a peptide; they must not share a reading's meaning.
    assert not cytotoxicity <= mic


def test_the_cytotoxicity_model_is_reproducible_from_the_catalogue(amp_catalog, trained_models):
    """Its predecessor arrived with the transfer package, trained on rows this
    deployment no longer has: retraining found nothing, the stale card survived, and
    a cytotoxicity gate was being answered by a model nobody could re-validate."""
    from amp.tools.model_cards import get_model_card
    from amp.tools.predictor_training import catalog_records
    # `model_artifact` is a REPO-relative path, so Path(...).exists() only held when pytest
    # happened to run from the repository root and failed from backend/. artifact_is_on_disk
    # resolves it against the repo root, which is the same check the serving code makes.
    from amp.tools.predictors import artifact_is_on_disk
    card = get_model_card("cytotoxicity_ic50_random_forest_baseline")
    rows = catalog_records("cytotoxicity_ic50_regressor")
    assert rows and card["train_size"] <= len(rows)
    assert artifact_is_on_disk(card)
    assert card["metrics"]["spearman"] > 0.25


def test_an_organism_class_model_is_used_when_the_request_names_any_of_its_members(trained_models):
    """A. baumannii has no model of its own, but it is Gram-negative, so the class
    model answers for it -- one step narrower than the pooled label."""
    named = [row["model_name"] for row in mic_rows({"application": "针对鲍曼不动杆菌的静脉用抗菌肽"})]
    assert "mic_gram_negative_random_forest_baseline" in named
    assert all("acinetobacter" not in name for name in named)
    # Gram-positive is served from 2026-10-14: it was withheld on +0.0187 with an interval
    # crossing zero, measured on the one partition `_cluster_split` returns, and over 16 varying
    # splits it is +0.0545 [+0.0432, +0.0649], positive in 16 of 16. So these requests now reach
    # a class model instead of the pooled label.
    for positive in ("MRSA wound infection", "Staphylococcus aureus", "革兰氏阳性"):
        named_positive = [r["model_name"] for r in mic_rows({"application": positive})]
        assert "mic_gram_positive_random_forest_baseline" in named_positive, positive
        assert all("gram_negative" not in name for name in named_positive), positive


def test_the_species_model_outranks_its_own_class_model(trained_models):
    rows = mic_rows({"application": "Klebsiella pneumoniae, ventilator-associated pneumonia"})
    names = {row["model_name"] for row in rows}
    assert {"mic_klebsiella_pneumoniae_random_forest_baseline",
            "mic_gram_negative_random_forest_baseline"} <= names
    reading = endpoint_readings({"predictions": rows})["mic_um"]
    assert reading["model_name"] == "mic_klebsiella_pneumoniae_random_forest_baseline"
    # Both losers stay visible beside it rather than disappearing.
    assert len(reading["other_models"]) == 2


def test_only_classes_whose_measured_gain_excluded_zero_are_served(trained_models):
    from amp.tools.model_cards import load_predictor_model_cards
    served = {card["organism_class"] for card in load_predictor_model_cards().values()
              if card.get("organism_class")}
    # Antifungal is the one class measured and still not served: +0.0365 [+0.0175, +0.0548] over
    # the varying-split mean, but only 13 of 16 splits positive and +0.0231 on the frozen
    # partition -- it passes one criterion and fails the other, which is recorded in
    # organism_model_decisions.json rather than shipped.
    assert served == {"gram_negative", "gram_positive"}
    for card in load_predictor_model_cards().values():
        if card.get("organism_class"):
            assert card["pooled_comparison"]["gain_ci95"][0] > 0, card["organism_class"]
