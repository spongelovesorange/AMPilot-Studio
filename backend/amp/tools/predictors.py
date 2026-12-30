"""Predictor ensemble for AMP Studio.

The ensemble keeps deterministic proxy models as a fallback and automatically
adds local baseline models when model cards and artifacts are present.
"""
from __future__ import annotations

from functools import lru_cache
import math
from pathlib import Path
from typing import Any

from .model_cards import get_model_card, load_predictor_model_cards, model_card_summary
from .sequence_utils import calculate_sequence_metrics
from .predictor_training import FEATURE_NAMES
from runtime.project_paths import repo_root


REPO_ROOT = repo_root()
PROXY_MODEL_NAMES = [
    "amp_classifier_proxy",
    "functional_label_proxy",
    "species_mic_proxy",
    "hemolysis_hc50_proxy",
    "cytotoxicity_proxy",
    "stability_half_life_proxy",
]
TRAINED_MODEL_NAMES = [
    "mic_random_forest_baseline",
    "hc50_random_forest_baseline",
    "cytotoxicity_ic50_random_forest_baseline",
    "hemolysis_percent_random_forest_baseline",
]
# `half_life_random_forest_baseline` was listed here and has no model card, because
# `collect_labelled_rows("half_life_regressor")` returns 0 rows: this corpus carries no
# measured peptide half-life. A name in this list is a claim that the model exists, and the
# stability field read "Not computed" rather than naming the gap for as long as the claim
# stood. The training configuration stays in predictor_training.TASKS, which is where a
# model that could be trained once data arrives belongs.
UNTRAINABLE_FOR_LACK_OF_DATA = ["half_life_random_forest_baseline"]

# Programs published by other groups, run as subprocesses and listed only when the
# program is actually installed. A missing external program removes its endpoint from
# the registry; it never falls back to a local estimate under the same name.
EXTERNAL_MODEL_NAMES = ["hemopi2_hc50_external", "macrel_amp_classifier_external"]

# A hemolysis reading is a percentage AT a concentration, so the model needs one.
# These are the points a screening assay is usually read at, and reporting the three together
# gives the shape of the response rather than a single derived threshold.
#
# They are NOT the three densest concentrations in this deployment's own training data, and
# saying so is the point. Measured over the 6,286 percent-lysis rows, which carry 2,642
# distinct concentrations: 100 uM has 597 rows (9.5%), 50 uM has 409 (6.5%), 200 uM has 171
# (2.7%) and 25 uM has 151 (2.4%). So 200 uM is better supported than 25 and is not reported.
#
# The totals fell on 2026-10-15, from 6,497 rows to 6,286, when the endpoint filter in
# `amp.measure.endpoints` removed 211 cell-death readings over 180 peptides that this task
# had been training on as haemolysis. The support behind each reported point barely moved
# -- 152/411/600 to 151/409/597 -- because the contamination was spread thin, which is
# exactly why nothing visible broke while it was there.
#
# That is deliberate. A therapeutic AMP's MIC is typically 2-32 uM, so whether a peptide lyses
# red cells at 25 uM is a question about its working concentration, while 200 uM is far above
# any dose anyone would give. Choosing the better-supported but decision-irrelevant point would
# be worse science, not better provenance. What was missing is the support count travelling
# with the number, so a reader can see that the 25 uM reading rests on 152 rows out of 6,497.
HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM = (25.0, 50.0, 100.0)
HEMOLYSIS_TRAINING_ROWS_AT_CONCENTRATION = {25.0: 151, 50.0: 409, 100.0: 597}
HEMOLYSIS_TRAINING_ROWS_TOTAL = 6286


def artifact_is_on_disk(card: dict[str, Any]) -> bool:
    """Whether this card's model file is actually there.

    `model_artifact` is a path RECORDED IN THE CARD, so testing it tests that someone wrote a
    path down. The cards are committed and `trained_models/` is gitignored, so a merge moves the
    card and leaves the file behind -- and on 2026-10-14 production ran for a few minutes with
    ten cards and eight artifacts, offering `mic_gram_positive` and `mic_staphylococcus_aureus`
    to a researcher who then got `None` for both. Not an error, a silent null beside a named
    model.

    Same shape as the generator availability check that reported `enabled: true` because
    `sys.executable` always exists: a declaration is not a capability.
    """
    artifact = card.get("model_artifact")
    if not artifact:
        return False
    path = Path(str(artifact))
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path.exists()


def _organism_cards() -> list[dict[str, Any]]:
    """Models trained on one organism, or on one class of organisms, whose artifact is present."""
    return [card for card in load_predictor_model_cards().values()
            if (card.get("organism") or card.get("organism_class"))
            and card.get("deployment_status") != "research_only" and artifact_is_on_disk(card)]


def _target_label(card: dict[str, Any]) -> str:
    organism = card.get("organism")
    if organism:
        return str(organism).capitalize()
    return {"gram_negative": "Gram-negative bacteria", "gram_positive": "Gram-positive bacteria",
            "fungus": "fungi"}.get(str(card.get("organism_class") or ""), "")


def _scenario_text(candidate: dict[str, Any], scenario: dict[str, Any] | None) -> str:
    scenario = scenario or {}
    constraints = scenario.get("constraints") or {}
    return " ".join(str(part) for part in (
        scenario.get("application"), scenario.get("target_organism"), scenario.get("target"),
        constraints.get("targets"), candidate.get("target_organism"))
        if part).lower()


def _organism_models_for(text: str) -> list[dict[str, Any]]:
    """Organism-specific and class-specific models, only when the request names one.

    A model trained on Pseudomonas measurements says nothing about anything else, so it
    is never reached for by genus, by a related species, or by an empty target. A request
    that names no organism gets the pooled model, which is what its label describes. When
    both a species model and its class model apply, both are offered and the screen takes
    whichever ranks unseen peptides better -- which is the species one.
    """
    from amp.tools.organism_classes import target_term_named, antimicrobial_target_context
    text = antimicrobial_target_context(text)
    return [card for card in _organism_cards()
            if any(target_term_named(text, term) for term in card.get("match_terms") or [])]


def _external_available(name: str) -> bool:
    if name == "hemopi2_hc50_external":
        from .hemopi2_adapter import hemopi2_configured
        return bool(hemopi2_configured()["enabled"])
    if name == "macrel_amp_classifier_external":
        from .macrel_adapter import macrel_configured
        return bool(macrel_configured()["enabled"])
    return False


def _model_registry(scenario_text: str = "") -> list[dict[str, Any]]:
    cards = load_predictor_model_cards()
    names = (PROXY_MODEL_NAMES
             + [name for name in TRAINED_MODEL_NAMES if name in cards and artifact_is_on_disk(cards[name])]
             + [card["model_name"] for card in _organism_models_for(scenario_text)]
             + [name for name in EXTERNAL_MODEL_NAMES if name in cards and _external_available(name)])
    return [get_model_card(name) for name in names if get_model_card(name)]


def prewarm_external_models(sequences: list[str]) -> dict[str, Any]:
    """Compute a whole batch in one subprocess before the per-candidate loop.

    Each external program pays its start-up cost once per batch instead of once per
    candidate. Nothing downstream depends on this having run: a candidate the prewarm
    missed is computed on its own when it is reached.
    """
    receipts = {}
    if _external_available("hemopi2_hc50_external"):
        from .hemopi2_adapter import predict_hc50
        try:
            receipts["hemopi2_hc50_external"] = predict_hc50(list(sequences))["receipt"]
        except Exception as exc:
            receipts["hemopi2_hc50_external"] = {"status": "unavailable", "reason": str(exc)}
    if _external_available("macrel_amp_classifier_external"):
        from .macrel_adapter import predict as predict_macrel
        try:
            receipts["macrel_amp_classifier_external"] = predict_macrel(list(sequences))["receipt"]
        except Exception as exc:
            receipts["macrel_amp_classifier_external"] = {"status": "unavailable", "reason": str(exc)}
    return receipts


def _external_prediction(model_name: str, sequence: str) -> dict[str, Any] | None:
    if model_name == "macrel_amp_classifier_external":
        return _macrel_prediction(sequence)
    if model_name != "hemopi2_hc50_external":
        return None
    from .hemopi2_adapter import predict_hc50
    try:
        result = predict_hc50([sequence])
    except Exception as exc:
        return {"prediction_type": "predicted HC50 uM", "value": None,
                "warning": f"HemoPI2 did not run: {exc}"}
    value = result["values"].get(str(sequence or "").strip().upper())
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        reason = result["receipt"].get("skipped", {}).get(sequence) or result["receipt"].get("reason") or "no value returned"
        return {"prediction_type": "predicted HC50 uM", "value": None,
                "warning": f"HemoPI2 returned no HC50 for this sequence: {reason}"}
    # No risk score is attached. The program returns a concentration; a risk number
    # derived from it here would be an uncalibrated invention of ours, not its output.
    return {"prediction_type": "predicted HC50 uM (HemoPI2)", "value": {"hc50_uM": round(float(value), 4)}}


def _macrel_prediction(sequence: str) -> dict[str, Any] | None:
    """Macrel's AMP probability, which is the only published model this deployment has for it.

    Macrel also returns a hemolysis probability. It travels in the same value so it is on the
    record, but it is deliberately not the hemolysis endpoint: it is a classification score and
    HemoPI2 returns a concentration, so the two answer different questions and neither converts
    into the other. Where they disagree, that disagreement is the finding, which is what the
    model card says and what keeping both here makes possible.
    """
    from .macrel_adapter import predict as predict_macrel

    try:
        result = predict_macrel([sequence])
    except Exception as exc:  # noqa: BLE001 - a missing program must not take the batch down
        return {"prediction_type": "AMP probability (Macrel)", "value": None,
                "warning": f"Macrel did not run: {exc}"}
    record = result["results"].get(str(sequence or "").strip().upper())
    probability = (record or {}).get("amp_probability")
    if not isinstance(probability, (int, float)) or not math.isfinite(float(probability)):
        reason = result.get("note") or ("non-standard residues" if sequence.strip().upper() in result.get("missing", [])
                                        else "no value returned")
        return {"prediction_type": "AMP probability (Macrel)", "value": None,
                "warning": f"Macrel returned no AMP probability for this sequence: {reason}"}
    return {
        "prediction_type": "AMP probability (Macrel)",
        "value": {
            "amp_probability": round(float(probability), 4),
            "is_amp": bool(record.get("is_amp")),
            "amp_family": record.get("amp_family") or "",
            "hemolytic_probability": record.get("hemolytic_probability"),
            "hemolysis_note": ("Macrel's own hemolysis call, a classification score and not an "
                              "HC50. It is a second published opinion beside HemoPI2's "
                              "concentration; neither converts into the other."),
        },
    }


# How far a model's held-out rank correlation may sit from the one its gain-over-pooled was
# measured at before the gain stops describing this model. 0.02 is smaller than the narrowest
# served interval's lower bound (+0.006) by a factor of three, so a drift that matters cannot
# hide under it.
GAIN_MEASUREMENT_TOLERANCE = 0.02


def pooled_comparison_for(card: dict[str, Any]) -> dict[str, Any]:
    """A card's gain over the pooled model, saying so when it predates the card's own model.

    `organism_model_decisions.json` is written by hand and has no generator, so it does not
    change when the regressors are retrained -- and they have been, twice, since it was
    measured on 2026-09-28. The result is one card carrying two generations of evidence:
    Klebsiella pneumoniae reports `metrics.spearman` 0.4352 from the current artifact beside a
    gain of +0.1245, CI [+0.009, +0.247], measured when that same model scored 0.5149. The
    pooled model it was compared against has improved since as well.

    A served decision whose interval barely excluded zero cannot be assumed to survive a drift
    an order of magnitude larger than its own lower bound. This does not re-decide anything --
    re-running the paired bootstrap requires settling how the pooled model's training set is
    kept clear of the target's test split, which the stored method does not record -- but a
    researcher reading the gain is told which model it was measured on.
    """
    comparison = dict(card.get("pooled_comparison") or {})
    if not comparison:
        return comparison
    from studio.screening import organism_model_decisions

    now = (card.get("metrics") or {}).get("spearman")
    name = card.get("model_name")
    measured_at = next((((decision.get("measurement") or {}).get("rank_correlation"))
                        for decision in organism_model_decisions()
                        if decision.get("model_name") == name), None)
    if not isinstance(now, (int, float)) or not isinstance(measured_at, (int, float)):
        return comparison
    if abs(float(now) - float(measured_at)) <= GAIN_MEASUREMENT_TOLERANCE:
        return comparison
    comparison["measured_on_an_earlier_model_of_this_target"] = {
        "rank_correlation_when_the_gain_was_measured": round(float(measured_at), 4),
        "rank_correlation_of_the_model_now_serving": round(float(now), 4),
        "note": ("The gain and its interval were measured on a previous training of this model "
                 "and have not been recomputed since it was retrained. Read the gain as the "
                 "reason this model was adopted, not as current evidence that it still beats "
                 "the pooled model."),
    }
    return comparison


def _bounded(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return round(max(low, min(high, value)), 4)


def _out_of_domain(length: int, valid: list[int]) -> bool:
    if not valid or len(valid) < 2:
        return True
    return length < valid[0] or length > valid[1]


def _feature_vector(metrics: dict[str, Any]) -> list[float]:
    counts = metrics.get("compositions") or {}
    values = {
        **metrics,
        "cys_count": counts.get("C", 0),
        "pro_count": counts.get("P", 0),
        "gly_count": counts.get("G", 0),
    }
    return [float(values.get(name) or 0.0) for name in FEATURE_NAMES]


@lru_cache(maxsize=8)
def _load_model_artifact(path_text: str) -> Any:
    import joblib

    path = Path(path_text)
    if not path.is_absolute():
        path = REPO_ROOT / path
    return joblib.load(path)


def _non_decreasing(values: list[float]) -> list[float]:
    """The closest non-decreasing series to these points, by least squares.

    Pool adjacent violators: while a block averages higher than the one after it, merge the
    two and use their mean. With equal weights that is the exact isotonic projection, and it
    is eight lines, so it costs no dependency.

    A running maximum would also be monotone and would be the wrong choice: it keeps the
    highest point and raises everything after it, so a model that read 62 % at 25 uM and 48 %
    at 50 would be reported as 62 % at both. The projection moves both points instead, which
    is what "the model could not order these doses" actually looks like.
    """
    blocks: list[list[float]] = []
    for value in values:
        blocks.append([float(value), 1.0])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, count = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += count
    out: list[float] = []
    for total, count in blocks:
        out.extend([total / count] * int(count))
    return out


def _hemolysis_dose_series(bundle: Any, metrics: dict[str, Any]) -> tuple[list[float], list[float]]:
    """Percent lysis at each reference concentration: the reported series, and the raw output.

    Percent lysis cannot fall as the dose rises. The regressor is given the concentration as
    two more features and has no constraint tying its three answers together, so it routinely
    ignores that: 194 of 316 saved candidates carried a series that fell somewhere, the worst
    reading 62.36 % at 25 uM, 48.33 % at 50 and 52.25 % at 100 -- fourteen points down for a
    doubling of dose. A wet-lab reader sees that at a glance, and it is not a modelling
    judgement to defend; it is impossible.

    So the reported series is the isotonic projection of the model's own points, and the raw
    points come back beside it. Both, because repairing this quietly would launder exactly the
    disagreement a reader needs to know about: a curve that had to be moved is a curve whose
    dose response this model could not resolve, however plausible the fitted numbers look.
    """
    import math as _math

    model = bundle.get("model") if isinstance(bundle, dict) else bundle
    base = _feature_vector(metrics)
    rows = [base + [_math.log10(c), c] for c in HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM]
    raw = [round(float(max(0.0, min(100.0, value))), 2) for value in model.predict(rows)]
    return [round(value, 2) for value in _non_decreasing(raw)], raw


def _features_for_bundle(bundle: Any, metrics: dict[str, Any]) -> list[float]:
    """The feature vector this artifact was trained on, built from the artifact's own record.

    The recipe is read from the artifact, never from `predictor_training.TASKS`. An artifact
    trained under one recipe and served under another is the failure mode that matters here:
    the deployed models are gitignored and travel separately from the code, so production has
    already run a generation behind its own model cards once. A table lookup would have served
    those old artifacts under the new recipe and been wrong by orders of magnitude without a
    single error.

    An artifact that records no feature_names is a pre-recipe one: base14, linear space.
    """
    from amp.tools.predictor_training import AAC_FEATURE_NAMES, aac_features

    names = (bundle.get("feature_names") if isinstance(bundle, dict) else None) or []
    vector = _feature_vector(metrics)
    if any(name in names for name in AAC_FEATURE_NAMES):
        vector = vector + aac_features(str(metrics.get("sequence") or ""))
    if names and len(vector) != len(names):
        raise ValueError(
            f"artifact expects {len(names)} features and this build produced {len(vector)}; "
            "the training recipe and the inference path have come apart")
    return vector


def _from_fitted_space(bundle: Any, value: float) -> float:
    """Undo the artifact's target transform. A missing record means linear, as it was."""
    from amp.tools.predictor_training import TARGET_SPACES

    name = (bundle.get("target_space") if isinstance(bundle, dict) else None) or "linear"
    if name not in TARGET_SPACES:
        raise ValueError(f"artifact declares an unknown target_space {name!r}")
    return float(TARGET_SPACES[name]["back"](value))


def _trained_prediction(model_name: str, card: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any] | None:
    artifact = card.get("model_artifact")
    if not artifact:
        return None
    try:
        bundle = _load_model_artifact(str(artifact))
        model = bundle.get("model") if isinstance(bundle, dict) else bundle
        if model_name == "hemolysis_percent_random_forest_baseline":
            value = float(_hemolysis_dose_series(bundle, metrics)[0][1])  # the 50 uM point, for the finite check
        else:
            fitted = float(model.predict([_features_for_bundle(bundle, metrics)])[0])
            value = _from_fitted_space(bundle, fitted)
        if not math.isfinite(value):
            raise ValueError("model returned a non-finite prediction")
    except Exception as exc:
        return {
            "prediction_type": card.get("task", "trained baseline"),
            "value": None,
            "warning": f"trained artifact unavailable: {exc}",
        }
    value = round(max(0.0, value), 4)
    if model_name.startswith("mic_"):
        target = _target_label(card)
        return {"prediction_type": "predicted MIC uM", "value": value,
                **({"target": target} if target else {})}
    if model_name == "hc50_random_forest_baseline":
        risk = _bounded(1.0 - min(value, 200.0) / 200.0)
        return {"prediction_type": "hemolysis risk / HC50", "value": {"risk": risk, "hc50_uM": value}}
    if model_name == "cytotoxicity_ic50_random_forest_baseline":
        risk = _bounded(1.0 - min(value, 250.0) / 250.0)
        return {"prediction_type": "mammalian cytotoxicity risk", "value": risk, "ic50_uM": value}
    if model_name == "hemolysis_percent_random_forest_baseline":
        fitted, raw = _hemolysis_dose_series(bundle, metrics)
        series = {f"at_{concentration:g}_uM": percent
                  for concentration, percent in zip(HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM, fitted)}
        moved = max((r - f for r, f in zip(raw, fitted)), default=0.0)
        return {"prediction_type": "predicted percent hemolysis by concentration",
                "value": series,
                # How many of the 6,286 training rows stand behind each point. 25 uM rests on
                # 151 of them and 200 uM, which is denser at 171, is not reported -- see the
                # note on HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM for why that is the right way
                # round. A reader comparing the three points should see that they are not
                # equally supported.
                "training_rows_at_concentration": {
                    f"at_{c:g}_uM": HEMOLYSIS_TRAINING_ROWS_AT_CONCENTRATION.get(c)
                    for c in HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM},
                "training_rows_total": HEMOLYSIS_TRAINING_ROWS_TOTAL,
                **({"dose_response_was_not_monotonic": {
                    "raw_percent": {f"at_{c:g}_uM": p for c, p in
                                    zip(HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM, raw)},
                    "largest_move_points": round(abs(moved), 2),
                    "note": ("This model's own answers fell as the dose rose, which cannot happen. "
                             "The series above is the closest non-decreasing fit to them; the raw "
                             "answers are here so the disagreement is on the record. Treat the dose "
                             "response as unresolved for this peptide."),
                   }} if any(abs(r - f) > 0.005 for r, f in zip(raw, fitted)) else {}),
                "unit": "percent lysis",
                "limitation": ("Percent lysis as read on a plate, which is what the source studies reported; "
                               "red-cell source, incubation and buffer still differ between them. It is not an "
                               "HC50 and must not be converted into one or into a selectivity ratio.")}
    return {"prediction_type": card.get("task", "trained baseline"), "value": value}


def predict_candidate(candidate: dict[str, Any], scenario: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    seq = str(candidate.get("sequence") or "")
    metrics = calculate_sequence_metrics(seq)
    length = int(metrics.get("length") or 0)
    charge = float(metrics.get("net_charge") or 0.0)
    hydro = float(metrics.get("hydrophobicity") or 0.0)
    aggregation = float(metrics.get("aggregation_proxy") or 0.0)
    solubility = float(metrics.get("solubility_proxy") or 0.0)
    scenario = scenario or {}
    target = str((scenario.get("constraints") or {}).get("targets") or scenario.get("target_organism") or "unknown")

    amp_probability = _bounded(0.38 + charge / 14.0 + abs(hydro) / 18.0 - aggregation / 5.0)
    mic = round(max(0.25, 96.0 - amp_probability * 70.0 + aggregation * 20.0), 3)
    hemolysis = _bounded(0.18 + aggregation * 0.55 + max(0.0, hydro) / 12.0 - solubility / 8.0)
    hc50 = round(max(1.0, 180.0 * (1.0 - hemolysis) + 5.0), 3)
    cyto = _bounded(hemolysis * 0.72 + aggregation * 0.22)
    stability = _bounded(0.62 + min(length, 30) / 100.0 - aggregation * 0.25)

    values = {
        "amp_classifier_proxy": {"prediction_type": "AMP probability", "value": amp_probability},
        "functional_label_proxy": {
            "prediction_type": "functional labels",
            "value": ["antibacterial"] + (["antibiofilm_review"] if "biofilm" in target.lower() else []),
        },
        "species_mic_proxy": {"prediction_type": "predicted MIC uM", "value": mic, "target": target},
        "hemolysis_hc50_proxy": {"prediction_type": "hemolysis risk / HC50", "value": {"risk": hemolysis, "hc50_uM": hc50}},
        "cytotoxicity_proxy": {"prediction_type": "mammalian cytotoxicity risk", "value": cyto},
        "stability_half_life_proxy": {"prediction_type": "stability score", "value": stability},
    }

    outputs = []
    for model in _model_registry(_scenario_text(candidate, scenario)):
        valid_length = model.get("valid_sequence_length") or model.get("valid_length") or [8, 60]
        value = (values.get(model["model_name"])
                 or _external_prediction(model["model_name"], seq)
                 or _trained_prediction(model["model_name"], model, metrics))
        if not value:
            continue
        out_domain = _out_of_domain(length, valid_length)
        card_summary = model_card_summary(model["model_name"])
        outputs.append(
            {
                "model_name": model["model_name"],
                "version": model.get("version", "v1.0-local-proxy"),
                "task": model.get("task", value["prediction_type"]),
                "training_dataset": model.get("training_dataset", "rules_proxy_not_trained"),
                "train_size": model.get("train_size", 0),
                "valid_size": model.get("valid_size", 0),
                "test_size": model.get("test_size", 0),
                "split_strategy": model.get("split_strategy", "not_applicable_proxy"),
                "metrics": model.get("metrics", {"status": "not_trained"}),
                "valid_sequence_length": valid_length,
                "supports_modification": bool(model.get("supports_modification", False)),
                "candidate_id": candidate.get("candidate_id", ""),
                "prediction_type": value["prediction_type"],
                "value": value["value"],
                **({"ic50_uM": value["ic50_uM"]} if "ic50_uM" in value else {}),
                "target": value.get("target", target),
                "confidence_interval": "proxy_no_ci" if model["model_name"] in PROXY_MODEL_NAMES else "not_provided_by_inference",
                "target_conditioned": bool(model.get("organism") or model.get("organism_class")),
                "target_scope": (f"Trained only on MIC measured against {_target_label(model)}; it was used "
                                 "because the request names that target. Material and assay conditions are still "
                                 "not model inputs." if (model.get("organism") or model.get("organism_class")) else
                                 "Sequence-feature baseline; requested organism, material and assay conditions are not model inputs."),
                **({"pooled_comparison": pooled_comparison_for(model)}
                   if (model.get("organism") or model.get("organism_class")) else {}),
                "uncertainty": "high" if out_domain else "medium",
                "out_of_domain": out_domain,
                "out_of_domain_warning": card_summary.get("out_of_domain_warning", ""),
                "calibration_status": card_summary.get("calibration_status", "not_calibrated"),
                "evidence_grade": card_summary.get("evidence_grade", "E4"),
                "warning": value.get("warning") or ("proxy model; do not treat as experimental fact" if model["model_name"] in PROXY_MODEL_NAMES else "external program run locally; do not treat as experimental fact" if model["model_name"] in EXTERNAL_MODEL_NAMES else "local baseline model; do not treat as experimental fact"),
                **({"external_program": model.get("external_program", {})} if model["model_name"] in EXTERNAL_MODEL_NAMES else {}),
                "model_card": card_summary,
            }
        )
    return outputs


# `summarize_predictions` was removed here. It had no caller anywhere in the repository and
# it produced three things that would have been wrong the moment one appeared:
#
#   * `amp_probability` from `by_type["AMP probability"]`, which is `amp_classifier_proxy`'s
#     formula 0.38 + charge/14 + |hydropathy|/18 - aggregation/5 -- constants chosen here;
#   * headline values resolved by dict overwrite, so which model answered depended on the
#     order models happen to appear in the registry rather than on anything about the models;
#   * `selectivity_index` as hc50/mic over whichever pair won that race. For melittin -- the
#     textbook cytolytic peptide -- that gave 41.8, reading as a 41-fold safety margin, while
#     `studio.screening.selectivity_index` over `endpoint_readings` gives 0.603: below 1,
#     correctly saying it lyses red cells before it inhibits growth. The hemolysis model's own
#     limitation text forbids exactly this conversion.
#
# The live path is `studio.screening.endpoint_readings`, which picks per endpoint by organism
# specificity and then by measured ranking ability, and records why in `chosen_because`.

