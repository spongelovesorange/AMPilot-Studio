"""An endpoint with no model says so, and says why, rather than reading "Not computed".

`stability_review` read "Not computed" for every candidate. It was not a transient failure:
`collect_labelled_rows("half_life_regressor")` returns 0 rows, because this corpus carries no
measured peptide half-life at all. The model named in `TRAINED_MODEL_NAMES` had therefore never
trained and has no model card, so it never ran -- and a name in that list is a claim that the
model exists.

"Not computed" and "there is no model for this" look the same to a researcher and mean
different things: the first invites waiting for the next run. Salt context has always named its
gap; stability now does too.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import build_evaluation_summary
from amp.tools.model_cards import load_predictor_model_cards
from amp.tools.predictor_training import TASKS, collect_labelled_rows
from amp.tools.predictors import TRAINED_MODEL_NAMES, UNTRAINABLE_FOR_LACK_OF_DATA


def test_there_is_genuinely_no_half_life_data(amp_catalog):
    """The premise. If data ever arrives this test fails and the model should be trained.

    It takes `amp_catalog` and asserts the *contrast* rather than a bare zero, because
    `collect_labelled_rows` returns [] for every task when the catalogue is absent -- and the
    catalogue is gitignored, so on a CI runner a bare `== []` would have passed by proving that
    a machine with no data has no half-life data.
    """
    assert collect_labelled_rows("half_life_regressor") == []
    assert len(collect_labelled_rows("mic_regressor")) > 1000, (
        "the catalogue is present but carries no MIC rows either, so the assertion above "
        "says nothing about half-life data specifically")


def test_every_name_in_the_trained_list_has_a_model_card():
    """The claim the list makes. `half_life_random_forest_baseline` had none for as long as it
    was listed, which is how the stability field came to look like a failure instead of a gap."""
    cards = load_predictor_model_cards()
    missing = sorted(name for name in TRAINED_MODEL_NAMES if name not in cards)
    assert not missing, f"declared as trained, no card exists: {missing}"


def test_the_untrainable_model_is_declared_rather_than_deleted():
    """Its training configuration is still right; only the data is absent. Saying so is more
    useful than silence, and keeps the next person from re-deriving the same conclusion."""
    assert "half_life_random_forest_baseline" in UNTRAINABLE_FOR_LACK_OF_DATA
    assert "half_life_random_forest_baseline" not in TRAINED_MODEL_NAMES
    assert "half_life_regressor" in TASKS, "the configuration should outlive the claim"


def test_stability_names_its_gap_instead_of_reading_not_computed():
    summary = build_evaluation_summary({}, {}, [], [])
    review = summary["stability_review"]
    assert review["status"] == "needs_evidence"
    assert review["label"] != "Not computed"
    assert "no stability model" in review["label"].lower()
    assert "half-life" in review["reason"].lower()


def test_a_stability_value_is_still_used_when_one_exists():
    """So the gap text cannot start hiding a real answer."""
    summary = build_evaluation_summary({"stability": {"stability_score": 0.7}}, {}, [], [])
    review = summary["stability_review"]
    assert review["status"] == "review"
    assert review["display_value"] == 0.7
    assert "reason" not in review


def test_a_protease_site_count_is_not_offered_as_a_half_life():
    """The one thing we do compute here is a liability scan, and the gap text says so.

    Treating a cleavage-site count as a stability estimate is the substitution this endpoint
    invites, and the heuristic is declared as a rule map rather than a measurement.
    """
    reason = build_evaluation_summary({}, {}, [], [])["stability_review"]["reason"].lower()
    assert "protease" in reason and "not a half-life" in reason
