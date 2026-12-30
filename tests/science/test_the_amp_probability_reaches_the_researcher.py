"""The AMP probability column read "Not computed" for every candidate, with Macrel installed.

Macrel was adopted, wrapped in an adapter, given a model card and covered by tests, and wired
to nothing: `EXTERNAL_MODEL_NAMES` never named it, so `predict_candidate` never called it, so
no record carrying an AMP probability ever reached the evaluation summary. The adapter's own
tests passed throughout, because they tested the adapter.

Two further defects sat behind it, both invisible until a value finally arrived:

  * `research.py` dropped any model without a `train_size`, under the reason "Rule proxy, not
    a validated biological endpoint". A program published by another group has no training-set
    size *of ours*. HemoPI2 survived only because its card records the authors' 1540 rows.
  * `_attribution_for` resolved the producing model by task word overlap and skipped any card
    without a Spearman. Macrel's card honestly records none, so its number was attributed to
    HemoPI2 on the single shared word "hemolysis", carrying HemoPI2's +0.42 with it.

Each test here fails if any one of those three regressions returns.
"""
import json
import pathlib

import pytest

from amp.analysis.candidate_evidence_dossier import (
    _attribution_for,
    build_evaluation_summary,
    external_program_facts,
)
from amp.tools.model_cards import load_predictor_model_cards
from amp.tools.predictors import EXTERNAL_MODEL_NAMES
from studio.research import why_a_model_output_is_not_evidence

MACREL = "macrel_amp_classifier_external"
HEMOPI2 = "hemopi2_hc50_external"
CARD_DIR = pathlib.Path(__file__).resolve().parents[2] / "backend/amp/data/model_cards"


def macrel_record(value=0.95):
    """The shape `build_prediction_records` produces for a Macrel output."""
    return {
        "candidate_id": "c1",
        "task": "AMP probability (antimicrobial / not) and hemolysis classification",
        "display_label": "AMP probability (Macrel)",
        "model_id": MACREL,
        "model_family": "external_adapter",
        "external_adapter": True,
        "status": "computed",
        "evidence_type": "PREDICTED",
        "output_value": {"amp_probability": value, "is_amp": True},
    }


def test_macrel_is_registered_as_an_external_model():
    """The one line whose absence made every other piece of the Macrel work unreachable."""
    assert MACREL in EXTERNAL_MODEL_NAMES
    assert MACREL in load_predictor_model_cards(), "the card's model_name must match the registry name"


def test_the_amp_probability_reaches_the_evaluation_summary():
    """End to end from a prediction record to the label the interface renders."""
    summary = build_evaluation_summary({}, {}, [macrel_record()], [])
    label = summary["amp_probability_label"]
    assert label["status"] == "review", f"still not computed: {label}"
    assert label["display_value"] == 0.95
    assert label["evidence_type"] == "PREDICTED"


def test_the_amp_probability_is_attributed_to_macrel_and_not_to_hemopi2():
    """The defect this is named for: a correct number under another model's name and statistics.

    Asserting the positive alone would have passed while the bug was live, because HemoPI2 is
    also a published method with a citation. The `!=` is the test.
    """
    attribution = _attribution_for(macrel_record())
    assert attribution["model_name"] == MACREL
    assert attribution["model_name"] != HEMOPI2
    assert "peerj.10555" in attribution["citation"]
    assert attribution["published_method"] is True
    assert attribution["program_license"] == "MIT"


def test_a_model_with_no_held_out_figure_of_ours_says_so_rather_than_borrowing_one():
    """HemoPI2's +0.4226 must not appear on a value Macrel produced."""
    attribution = _attribution_for(macrel_record())
    assert attribution["held_out_rank_correlation"] is None
    assert attribution.get("held_out_r2") is None
    assert "ranks_candidates" not in attribution, (
        "a model with no held-out figure cannot claim it ranks candidates")
    assert attribution["held_out_note"]


def test_identity_comes_from_the_record_even_when_the_task_text_matches_another_card():
    """The record wins over the task-overlap search, which is the whole repair.

    This record's task is worded to match the HemoPI2 card as strongly as possible while
    naming Macrel in `model_id`.
    """
    record = dict(macrel_record())
    record["task"] = "hemolysis regression external program classification probability"
    assert _attribution_for(record)["model_name"] == MACREL


def test_a_record_naming_no_known_model_still_falls_back_to_the_task_search():
    """The fallback the search was written for, kept: `model_id` is the pipeline, not a model."""
    record = dict(macrel_record())
    record["model_id"] = "AMP-Select pipeline"
    record["task"] = "hemolysis HC50 regression"
    assert _attribution_for(record)["model_name"] == HEMOPI2


@pytest.mark.parametrize("name", [MACREL, HEMOPI2])
def test_every_external_card_states_its_citation_and_licence(name):
    """One accessor over two card shapes, proven on both.

    HemoPI2 nests citation and licence under `external_program`; Macrel carries them at the top
    level. Reading one shape only is what made a published model look unpublished.
    """
    facts = external_program_facts(load_predictor_model_cards()[name])
    assert facts["citation"], f"{name} declares an external program but no citation"
    assert facts["license"], f"{name} declares an external program but no licence"


def test_a_local_model_is_not_passed_off_as_a_published_one():
    """The reverse direction, so the accessor cannot start returning a citation for everything."""
    local = load_predictor_model_cards()["cytotoxicity_ic50_random_forest_baseline"]
    assert external_program_facts(local) == {}
    assert _attribution_for({"status": "computed", "model_id": "cytotoxicity_ic50_random_forest_baseline",
                             "task": "mammalian cytotoxicity IC50 regression baseline"},
                            )["published_method"] is False


def test_the_published_program_survives_the_rule_proxy_filter():
    """`research.py` excluded on a missing `train_size`, which a program we did not train has.

    Macrel's card records no train_size by design --
    `test_the_card_does_not_quote_a_spearman_we_did_not_compute` requires it -- so the card is
    read here rather than assumed, and the real rule is called rather than reproduced.
    """
    card = json.loads((CARD_DIR / "amp_probability_macrel_external.json").read_text())
    assert not card.get("train_size"), "this test is meaningless if the card gains a train_size"
    assert card.get("external_program"), "the card must declare its external program"
    assert why_a_model_output_is_not_evidence(
        {"model_name": MACREL, "train_size": 0,
         "external_program": card["external_program"]}) is None


def test_a_rule_proxy_is_still_kept_out():
    """The six hand-written formulas the filter exists for, and the reason it gives for them."""
    reason = why_a_model_output_is_not_evidence(
        {"model_name": "amp_classifier_proxy", "train_size": 0})
    assert reason and "proxy" in reason.lower()


def test_a_local_model_with_no_training_set_is_kept_out_for_its_own_reason():
    """The second judgement, which used to be delivered under the first one's wording."""
    reason = why_a_model_output_is_not_evidence(
        {"model_name": "some_local_baseline", "train_size": 0})
    assert reason and "proxy" not in reason.lower(), (
        "a local model with no training set is not a rule proxy and must not be called one")


def test_a_trained_local_model_is_evidence():
    """So the rule cannot become "exclude everything"."""
    assert why_a_model_output_is_not_evidence(
        {"model_name": "mic_random_forest_baseline", "train_size": 2991}) is None
