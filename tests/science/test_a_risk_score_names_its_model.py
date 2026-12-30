"""A 0-1 score in the summary says which model produced it and whether that model can rank.

The interface showed "general toxicity 0.91 -- Higher concern". 0.91 reads like a probability.
Underneath it is a mammalian cytotoxicity IC50 from this repository's 273-row regressor, whose
held-out R-squared is -0.830: worse than answering with the training mean for every peptide.
HemoPI2 -- published, peer reviewed, Commun Biol 2025 -- reaches the same function and came out
looking identical. Eight of the nine predictions here are this repository's own random forests
with no citable publication and one is published, and the summary gave a reader no way to tell
which they were looking at.

The record the summary reads carries `model_id: "AMP-Select pipeline"` and no metrics, so the
model and its quality are resolved from the model cards by task.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import _attribution_for, _summary_label


def record(task):
    return {"model_id": "AMP-Select pipeline", "task": task, "status": "computed"}


def test_the_cytotoxicity_score_names_the_in_house_model_and_its_negative_r2():
    label = _summary_label(0.91, "risk", record("cytotoxicity_risk"))
    assert label["display_value"] == 0.91 and label["label"] == "Higher concern"
    assert label["model_name"] == "cytotoxicity_ic50_random_forest_baseline"
    assert label["held_out_r2"] < 0, "the R-squared that makes this not a concentration is gone"
    assert label["published_method"] is False


def test_the_hemolysis_score_is_attributed_to_the_published_model():
    """The one prediction in the stack with a peer-reviewed paper behind it has to be
    distinguishable from the eight that do not."""
    label = _summary_label(0.4, "risk", record("hemolysis_risk"))
    assert label["model_name"] == "hemopi2_hc50_external"
    assert label["published_method"] is True
    assert label["held_out_rank_correlation"] == pytest.approx(0.4226, abs=1e-4)


def test_ranks_candidates_follows_the_floor_the_screen_uses():
    """A score the screen refuses to rank on must not read as rankable to a researcher.

    This used to be tested against the in-house HC50 model, which sat at 0.2293 against the
    0.25 floor and was the only real case below it. The recipe retrain took it to 0.4124, so
    **no model in the stack is below the floor any more** and the rule has to be exercised on a
    constructed card instead. `test_no_card_is_below_the_ranking_floor_any_more` records the
    fact, so that if a future retrain puts one back the rule has a live case again.
    """
    from amp.analysis.candidate_evidence_dossier import _attribution_from_card
    from studio.screening import RANK_CORRELATION_FLOOR

    below = _attribution_from_card({"model_name": "constructed_below_floor",
                                    "metrics": {"spearman": RANK_CORRELATION_FLOOR - 0.01}})
    assert below["ranks_candidates"] is False

    at_floor = _attribution_from_card({"model_name": "constructed_at_floor",
                                       "metrics": {"spearman": RANK_CORRELATION_FLOOR}})
    assert at_floor["ranks_candidates"] is True, "the floor is inclusive"

    for task in ("cytotoxicity_risk", "hemolysis_risk"):
        label = _summary_label(0.5, "risk", record(task))
        assert label["ranks_candidates"] is True
        assert label["held_out_rank_correlation"] >= RANK_CORRELATION_FLOOR


def test_no_card_is_below_the_ranking_floor_any_more():
    """An outcome of the recipe retrain worth stating: the floor excludes nothing today.

    Before it, the in-house HC50 model was at 0.2293 and was therefore refused as a ranker,
    which is why HemoPI2 answered that endpoint by default rather than by comparison. If this
    test fails, a model has dropped below the floor and the test above has a real case again.
    """
    from amp.tools.model_cards import load_predictor_model_cards
    from studio.screening import RANK_CORRELATION_FLOOR

    below = {name: (card.get("metrics") or {}).get("spearman")
             for name, card in load_predictor_model_cards().items()
             if isinstance((card.get("metrics") or {}).get("spearman"), (int, float))
             and (card["metrics"]["spearman"] < RANK_CORRELATION_FLOOR)}
    assert not below, f"these are below the {RANK_CORRELATION_FLOOR} floor again: {below}"


def test_a_score_with_no_model_card_says_so_instead_of_guessing():
    """The solubility score is a local heuristic with no card and no held-out figure. None is
    the honest answer; picking the nearest card by a loose word match would attribute a
    heuristic to a regressor."""
    label = _summary_label(0.797, "positive", record("solubility"))
    assert label["held_out_rank_correlation"] is None
    assert label.get("published_method") is None


def test_a_missing_value_is_still_not_computed():
    assert _summary_label(None, "risk", record("cytotoxicity_risk"))["status"] == "not_computed"
    assert _summary_label("", "risk", record("cytotoxicity_risk"))["evidence_type"] == "UNKNOWN"


def test_no_source_means_no_invented_attribution():
    label = _summary_label(0.5, "risk", None)
    assert "model_name" not in label and "held_out_rank_correlation" not in label
    assert _attribution_for(None) == {}


def test_every_predicted_summary_score_can_be_attributed():
    """The eight tasks the summary builds a score from. Each must resolve to a card or say it
    cannot -- what is forbidden is a bare number with neither."""
    for task in ("cytotoxicity_risk", "hemolysis_risk", "hemolysis", "mic", "solubility",
                 "stability", "amp_likeness_or_activity", "gram_negative_context"):
        attribution = _attribution_for(record(task))
        assert "measures" in attribution, task
        assert "held_out_rank_correlation" in attribution, task


def test_the_metric_is_named_for_the_quantity_not_the_field_it_sits_in():
    """It was declared as "General toxicity risk" via "configured_model_adapter". Both halves
    were wrong: no external toxicity model is configured -- external_model_summary.configured
    is 0 -- and the number comes from this repository's own cytotoxicity IC50 regressor, 273
    rows, held-out R-squared -0.99, bounded as 1 - min(IC50, 250)/250.

    General toxicity and mammalian cell cytotoxicity are different questions. The published
    method for the first, ToxinPred 3.0, was evaluated and rejected -- it scores nisin, a GRAS
    food preservative, 0.70 Toxin -- so there is nothing to point the old name at.
    """
    from amp.evaluation.registry import metric_catalog_rows

    rows = {row["metric_id"]: row for row in metric_catalog_rows()}
    assert "general_toxicity_risk" not in rows, "the name that claimed the wrong quantity is back"
    metric = rows["mammalian_cytotoxicity_risk"]
    assert "cytotoxicity" in metric["name"].lower()
    assert metric["method_id"] == "local_cytotoxicity_ic50_regressor", (
        "configured_model_adapter claims an external model; there is none")
    assert metric["evidence_type"] == "PREDICTED"


def test_the_interface_does_not_call_it_general_toxicity():
    """What a researcher reads is the column header, so the rename has to reach the template."""
    import pathlib

    panel = (pathlib.Path(__file__).resolve().parents[2]
             / "frontend/studio/components/ResearchPanel.vue").read_text()
    assert "'Toxicity review'" not in panel, "the generic header is back"
    assert "Mammalian cytotoxicity" in panel
    # Read from the card rather than restating it. This assertion used to hardcode "R² -0.99"
    # and went stale the moment the endpoint was refitted, which is the failure the quoted-figure
    # guard exists for -- a test is one more copy of the number.
    import json

    card = json.loads((pathlib.Path(__file__).resolve().parents[2] / "backend/amp/data"
                       / "model_cards/cytotoxicity_ic50_regressor_baseline.json")
                      .read_text(encoding="utf-8"))
    quoted = f"R\u00b2 \u2212{abs(round(float(card['metrics']['r2']), 2)):.2f}"
    assert quoted in panel, (
        f"the header no longer says how good the model is: expected {quoted!r} from the card")
