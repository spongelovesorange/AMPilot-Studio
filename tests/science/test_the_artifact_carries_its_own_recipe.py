"""A model that predicts log10 and an inference path that does not invert it is silent ruin.

The upgrade study adopted a per-endpoint recipe: log10 for the concentration endpoints, the
20 amino-acid fractions for the MIC ones, `max_features='sqrt'` where its interval excluded
zero. Each of those changes the contract between training and inference, and the two live in
different modules:

  training   predictor_training._features(sequence) (+ aac_features), label -> space["to"]
  inference  predictors._feature_vector(metrics) (+ aac_features), prediction -> space["back"]

If they come apart, nothing raises. A log10 MIC model served without the inverse returns 1.5
where the answer is 32 uM, and the number looks entirely plausible. The deployed .joblib files
are gitignored and travel separately from the code -- production has already run a generation
behind its own model cards once -- so the recipe is read off the ARTIFACT and never from the
task table: an old artifact must keep being served the old way.
"""
import math

import pytest
from sklearn.ensemble import RandomForestRegressor

from amp.tools.predictor_training import (
    AAC_FEATURE_NAMES,
    FEATURE_NAMES,
    TARGET_SPACES,
    TASKS,
    _features,
    aac_features,
    feature_names_for,
)
from amp.tools.predictors import _features_for_bundle, _feature_vector, _from_fitted_space
from amp.tools.sequence_utils import calculate_sequence_metrics

SEQUENCES = ["GIGKFLHSAKKFGKAFVGEIMNS", "GIGAVLKVLTTGLPALISWIKRKRQQ",
             "KKKKKKKKKK", "ILPWKWPWWPWRR", "LLGDFFRKSKEKIGKEFKRIVQRIKDFLRNLVPRTES"]


@pytest.mark.parametrize("sequence", SEQUENCES)
def test_training_and_inference_build_the_same_base_features(sequence):
    """Two implementations of the same 14 numbers, in two modules. They must agree exactly."""
    assert _features(sequence) == pytest.approx(
        _feature_vector(calculate_sequence_metrics(sequence)), abs=1e-9)


@pytest.mark.parametrize("sequence", SEQUENCES)
def test_training_and_inference_agree_with_the_composition_features_too(sequence):
    bundle = {"feature_names": feature_names_for("aac"), "target_space": "log10"}
    assert _features(sequence) + aac_features(sequence) == pytest.approx(
        _features_for_bundle(bundle, calculate_sequence_metrics(sequence)), abs=1e-9)


def test_the_composition_features_are_fractions_that_sum_to_one():
    for sequence in SEQUENCES:
        assert sum(aac_features(sequence)) == pytest.approx(1.0, abs=1e-9)
    assert aac_features("") == [0.0] * 20


def test_a_log10_artifact_is_served_in_micromolar(tmp_path):
    """The round trip, end to end through the real inference entry point."""
    import joblib

    from amp.tools.predictors import _trained_prediction

    rows = [(_features(s), 10.0 + 40.0 * i) for i, s in enumerate(SEQUENCES)]
    model = RandomForestRegressor(n_estimators=8, random_state=0).fit(
        [f for f, _ in rows], [math.log10(y) for _, y in rows])
    path = tmp_path / "mic_log.joblib"
    joblib.dump({"model": model, "feature_names": list(FEATURE_NAMES),
                 "task_key": "mic_regressor", "target_space": "log10"}, path)

    metrics = calculate_sequence_metrics(SEQUENCES[0])
    raw = float(model.predict([_feature_vector(metrics)])[0])
    served = _trained_prediction("mic_random_forest_baseline",
                                 {"model_artifact": str(path), "task": "MIC"}, metrics)

    assert served["value"] == pytest.approx(round(10.0 ** raw, 4), abs=1e-3)
    assert served["value"] > 1.0, "a log10 prediction served raw would be well under 1"
    assert raw < 2.0, "this fixture only discriminates while the log value is small"


def test_an_artifact_with_no_recorded_space_is_served_linear(tmp_path):
    """Every artifact on disk today predates the recipe, production's included."""
    assert _from_fitted_space({"feature_names": list(FEATURE_NAMES)}, 32.0) == 32.0
    assert _from_fitted_space(None, 32.0) == 32.0
    assert _from_fitted_space({"target_space": "linear"}, 32.0) == 32.0
    assert _from_fitted_space({"target_space": "log10"}, 1.5) == pytest.approx(10 ** 1.5)


def test_an_unknown_space_is_refused_rather_than_guessed():
    with pytest.raises(ValueError, match="unknown target_space"):
        _from_fitted_space({"target_space": "ln"}, 1.0)


def test_a_feature_count_mismatch_raises_instead_of_predicting():
    """The loud failure that stands in for the silent one: serving a 34-feature artifact from
    a 14-feature build would otherwise reach sklearn and be a shape error several frames away,
    or -- worse, if the counts happened to match -- no error at all."""
    bundle = {"feature_names": feature_names_for("aac") + ["aac_X"], "target_space": "log10"}
    with pytest.raises(ValueError, match="come apart"):
        _features_for_bundle(bundle, calculate_sequence_metrics(SEQUENCES[0]))


def test_the_recipe_is_per_endpoint_and_these_are_the_measured_settings():
    """Changing one of these is changing what was measured, so the test states the measurement.

    Every figure here is paired over seeds on the 80 %-identity transitive split, at the forest
    this pipeline actually ships (80 trees, min_samples_leaf=3). See docs/evaluation.md.
    """
    expected = {
        # log10 +0.065 Spearman, AAC +0.028, sqrt +0.010 -- all intervals excluding zero
        "mic_regressor": ("log10", "aac", "sqrt"),
        # log10 adopted on the ordering gain; sqrt not distinguishable here, so not claimed
        "hc50_regressor": ("log10", "aac", None),
        # a bounded 0-100 percentage: log is the wrong space, AAC measured worse
        "hemolysis_percent_regressor": ("linear", "", "sqrt"),
        # log10 adopted 2026-10-14 on +0.1125 Spearman over 16 VARYING splits; the -0.151
        # that rejected it was 12 forest seeds on the one partition _cluster_split returns
        "cytotoxicity_ic50_regressor": ("log10", "", None),
    }
    for task, (space, extra, max_features) in expected.items():
        cfg = TASKS[task]
        assert cfg["target_space"] == space, task
        assert (cfg.get("extra_features") or "") == extra, task
        assert cfg.get("max_features") == max_features, task


def test_cytotoxicity_fits_in_log10_and_the_card_will_look_worse_for_it():
    """The one endpoint where the shipped partition and the split distribution disagree.

    On the partition `_cluster_split` always returns, log10 is much worse at ordering: Spearman
    0.4898 -> 0.3385, delta -0.1513 +/- 0.0347, 0 of 12 forest seeds positive. That measurement
    is real and reproduces exactly; it is also one draw, and this endpoint has 457 rows and a
    per-split Spearman sd near 0.15. Over 16 cluster-disjoint splits that vary, log10 wins on
    all three metrics with every interval excluding zero: Spearman +0.1125 [+0.0649, +0.1599]
    (13/16), R2 in uM +0.3342 [+0.0738, +0.6366], median fold error -0.2489 [-0.4125, -0.0844].

    Which recipe generalises is a question about unseen peptides, so it is answered by the mean
    over splits and not by the split the artifact happens to be scored on. The consequence is
    that the model card -- which reports that one partition -- shows a LOWER Spearman than
    before (0.4668 -> 0.3917). That is expected, it is not a regression, and this test exists so
    that nobody reverts the recipe to make the card's number go back up.
    """
    assert TASKS["cytotoxicity_ic50_regressor"]["target_space"] == "log10"
    assert TASKS["cytotoxicity_ic50_regressor"].get("extra_features") in ("", None)


def test_every_log10_task_has_strictly_positive_labels_today():
    """The guard exists because log10 of a non-positive label raises out of a lambda, several
    frames from anything naming the task. No endpoint has one now; a changed catalogue must
    get a reason rather than a math domain error."""
    from amp.tools.predictor_training import collect_labelled_rows

    for task, cfg in TASKS.items():
        if cfg.get("target_space") != "log10":
            continue
        rows = collect_labelled_rows(task)
        assert not [r for r in rows if float(r["label"]) <= 0], task


def test_the_feature_name_list_is_built_in_one_place():
    assert feature_names_for("") == list(FEATURE_NAMES)
    assert feature_names_for("aac") == list(FEATURE_NAMES) + AAC_FEATURE_NAMES
    assert len(feature_names_for("aac")) == 34
    assert set(TARGET_SPACES) == {"linear", "log10"}
