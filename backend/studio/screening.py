"""Turn a researcher's stated requirement into a checkable gate over saved endpoints.

A researcher who says "hemolysis must be low, we are going into mice" has stated a
constraint, not a preference. Prose alone cannot enforce it: the endpoints live in
each candidate's saved predictions under three different shapes, so comparing them
is arithmetic nobody was doing. This module does that arithmetic once, records how
many candidates actually clear the stated bar, and keeps the answer attached to the
model quality that produced it.

Nothing here ranks safety or efficacy. Each endpoint is read from whichever available
model orders unseen peptides best, and a model that cannot order them at all makes the
criterion resting on it not_assessable rather than a pass or a fail. What a gate can
answer -- does any candidate in this batch meet the number the researcher asked for,
under the only estimates available -- is worth answering before anyone pays for
synthesis, and "none of them" is a result.
"""
from __future__ import annotations

import json
import math
import re

from amp.tools.model_cards import MODEL_CARD_DIR
from amp.tools.organism_classes import target_term_named, antimicrobial_target_context

_DECISIONS = None
_STRAIN = None

# Saved predictions do not share one shape (see predictors.py and
# matched_predicted_value in research): MIC is a bare float in `value`,
# HC50 is nested under value['hc50_uM'] beside an uncalibrated risk score, and
# IC50 sits in its own `ic50_uM` key while `value` holds a risk score instead.
# Reading `value` uniformly would silently compare a concentration against a
# risk score, so each endpoint is matched on the model's own task text.
_TASK_PATTERNS = {
    "mic": re.compile(r"\bMIC\b|minimum inhibitory", re.IGNORECASE),
    "hc50": re.compile(r"\bHC50\b|hemoly", re.IGNORECASE),
    "ic50": re.compile(r"\bIC50\b|cytotox", re.IGNORECASE),
}

GATE_FIELDS = (
    "min_selectivity_index", "min_cytotoxicity_selectivity", "max_predicted_mic_um", "min_predicted_hc50_um",
    "min_length", "max_length", "min_net_charge", "max_net_charge",
    "exclude_cysteine", "exclude_oxidation_liability",
)

_CRITERION_LABELS = {
    "min_selectivity_index": "selectivity index (predicted HC50 / predicted MIC)",
    "min_cytotoxicity_selectivity": "cytotoxicity margin (predicted IC50 / predicted MIC)",
    "max_predicted_mic_um": "predicted MIC",
    "min_predicted_hc50_um": "predicted HC50",
    "min_length": "length", "max_length": "length",
    "min_net_charge": "net charge", "max_net_charge": "net charge",
    "exclude_cysteine": "cysteine exclusion",
    "exclude_oxidation_liability": "oxidation-sensitive residue exclusion",
}


def _why_not_served(measurement: dict) -> str:
    """The actual reason this target has no model of its own, per target.

    There are three, and for most of the project's life this sentence asserted one of them for
    every case. After the 2026-10-14 re-measurement that was wrong for the commonest case:
    P. aeruginosa and antifungal both have gains whose interval DOES exclude zero, and are
    withheld because too few individual splits are positive -- telling a researcher the interval
    crossed zero would be a false statement about a published number sitting on the same screen.
    """
    low, high = (measurement.get("gain_ci95") or [None, None])[:2]
    positive = str(measurement.get("splits_positive") or "")
    if high is not None and high < 0:
        return ("the pooled model measured BETTER on that target than its own specialist "
                f"(gain {measurement.get('measured_gain_in_rank_correlation')}, 95% interval "
                f"[{low}, {high}])")
    if low is not None and low <= 0:
        return ("its rank correlation minus the pooled model's did not exclude zero under a "
                f"paired bootstrap (95% interval [{low}, {high}])")
    if positive:
        return (f"its mean gain did exclude zero (95% interval [{low}, {high}]) but it was "
                f"positive on only {positive} cluster-disjoint splits, so a single fresh split "
                "would as often as not go the other way")
    return "its measured gain did not meet the rule for serving a target-specific model"


def organism_model_decisions():
    """Every target whose own MIC model was measured, served or not.

    Read from the card the training run writes. A deployment without it simply has no
    decisions to report, which is different from having decided nothing.
    """
    global _DECISIONS
    if _DECISIONS is None:
        path = MODEL_CARD_DIR / "organism_model_decisions.json"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            _DECISIONS = list(document.get("decisions") or [])
        except (OSError, ValueError):
            _DECISIONS = []
    return _DECISIONS


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _task_text(prediction):
    return str(prediction.get("task") or "") + " " + str(prediction.get("prediction_type") or "")


def _answers_the_organism_asked_about(prediction):
    """2 for a model trained on the named species, 1 for its class, 0 for the pooled label.

    A model only reaches a candidate's predictions when the request named its target -- that
    routing happens in predictors._organism_models_for -- so presence already means "this was
    asked about". Which of them answers was decided by held-out ranking alone, and after the
    hydrophobic moment was corrected and the regressors retrained, that flipped: the
    K. pneumoniae model fell to 0.4352 and the Gram-negative model rose to 0.4429, so a
    request naming K. pneumoniae began being answered by a Gram-negative-pooled label.

    That is two rules answering one question. organism_model_decisions.json gates which
    target-specific models may serve at all, by a paired bootstrap on each target's own
    held-out split, served only where the 95% interval of the gain over pooled excludes zero
    -- a stated method with an interval. The screen's rule was "whichever currently ranks
    better", which is the ad-hoc one, and it silently overrode the gated decision. The gated
    one wins: a defined label for the organism in the question is the entire reason these
    models exist, and the pooled label's indefiniteness is what the file's own `what` field
    says it was built to avoid. Ranking still decides between models of equal specificity,
    which is what it was added for -- a local HC50 baseline against HemoPI2.
    """
    name = str(prediction.get("model_name") or "")
    for decision in organism_model_decisions():
        if decision.get("model_name") != name or not decision.get("served"):
            continue
        return 2 if decision.get("kind") == "organism" else 1
    return 0


def _ranking_ability(prediction):
    """How well this model ordered peptides it had not seen. Higher is better.

    Two models can estimate the same endpoint -- a local baseline and an external
    program both predict HC50. Whichever is listed first is an accident of the
    registry, so the reading comes from the one that ranks better on held-out data,
    which is the only thing a shortlist actually asks of it.
    """
    metrics = prediction.get("metrics") if isinstance(prediction.get("metrics"), dict) else {}
    rho = metrics.get("spearman")
    if _finite(rho):
        return (2, float(rho))
    r2 = metrics.get("r2")
    return (1, float(r2)) if _finite(r2) else (0, 0.0)


def endpoint_readings(candidate):
    """Read this candidate's MIC/HC50/IC50 estimates in uM, each with its own model.

    Only a correctly shaped value for that endpoint's own model is returned; a
    missing endpoint stays missing rather than falling back to a risk score. Where
    several models offer the same endpoint, the best-ranking one is used and the
    others are listed beside it as second opinions.
    """
    found_by_endpoint = {}
    for prediction in candidate.get("predictions") or []:
        task = _task_text(prediction)
        value = prediction.get("value")
        found = None
        if _TASK_PATTERNS["mic"].search(task) and _finite(value):
            found = ("mic_um", value)
        elif _TASK_PATTERNS["hc50"].search(task) and isinstance(value, dict) and _finite(value.get("hc50_uM")):
            found = ("hc50_um", value["hc50_uM"])
        elif _TASK_PATTERNS["ic50"].search(task) and _finite(prediction.get("ic50_uM")):
            found = ("ic50_um", prediction["ic50_uM"])
        if found:
            found_by_endpoint.setdefault(found[0], []).append((prediction, float(found[1])))

    readings = {}
    for endpoint, entries in found_by_endpoint.items():
        entries.sort(key=lambda entry: (_answers_the_organism_asked_about(entry[0]),
                                        _ranking_ability(entry[0])), reverse=True)
        prediction, value = entries[0]
        readings[endpoint] = {
            "value": round(value, 4),
            "unit": "uM",
            "model_name": prediction.get("model_name"),
            "validation_status": prediction.get("validation_status"),
            "out_of_domain": bool(prediction.get("out_of_domain", True)),
            "chosen_because": ("the only model offering this endpoint" if len(entries) == 1 else
                               "trained on the organism the request named, which the other models offering "
                               "this endpoint were not"
                               if _answers_the_organism_asked_about(prediction)
                               > max(_answers_the_organism_asked_about(other) for other, _ in entries[1:])
                               else "ranks unseen peptides better than the other models offering this endpoint"),
            # What this number is an estimate *of*. A target-conditioned model answers for
            # the target it was trained on, which is not always the one that was asked
            # about, and the model name is the only other place that is written down.
            "target": prediction.get("target"),
            "target_scope": prediction.get("target_scope"),
            # Carried so a caller can print the validation state beside the number rather than
            # in a footnote under it. A held-out R2 at or below zero means the model explains
            # none of the variance, and that belongs on the figure it produced.
            "held_out_r2": (prediction.get("metrics") or {}).get("r2"),
            "held_out_rank_correlation": (prediction.get("metrics") or {}).get("spearman"),
            "other_models": [{"model_name": other.get("model_name"), "value": round(other_value, 4),
                              "held_out_rank_correlation": (other.get("metrics") or {}).get("spearman")}
                             for other, other_value in entries[1:]],
        }
    return readings


def selectivity_index(readings):
    """Predicted HC50 divided by predicted MIC.

    A ratio of two exploratory estimates. Below 1 the same model expects red-cell
    lysis at a lower concentration than growth inhibition, which contradicts a
    stated low-hemolysis requirement. It is never a measured therapeutic index.
    """
    mic = (readings.get("mic_um") or {}).get("value")
    hc50 = (readings.get("hc50_um") or {}).get("value")
    if not _finite(mic) or not _finite(hc50) or mic <= 0:
        return None
    return round(hc50 / mic, 3)


def cytotoxicity_selectivity(readings):
    """Predicted mammalian IC50 divided by predicted MIC.

    A second, independent selectivity view: cytotoxicity to mammalian cells rather
    than lysis of red cells specifically. It answers a different assay question and
    must not be reported as a hemolysis result. It is here because it was the only
    selectivity view left when no hemolysis model could order candidates; it stays
    because red-cell lysis and mammalian cytotoxicity are genuinely different
    questions, and a candidate can pass one while failing the other.
    """
    mic = (readings.get("mic_um") or {}).get("value")
    ic50 = (readings.get("ic50_um") or {}).get("value")
    if not _finite(mic) or not _finite(ic50) or mic <= 0:
        return None
    return round(ic50 / mic, 3)


def _liabilities(candidate):
    signals = (candidate.get("dossier", {}).get("candidate_dossier", {})
               .get("metric_sections", {}).get("heuristic_risk_signals", []) or [])
    codes = set()
    for signal in signals:
        text = " ".join(str(signal.get(key, "")) for key in ("code", "label", "reason", "basis"))
        if re.search(r"oxidation", text, re.IGNORECASE):
            codes.add("oxidation")
        if re.search(r"deamidation", text, re.IGNORECASE):
            codes.add("deamidation")
        if re.search(r"isomeri", text, re.IGNORECASE):
            codes.add("aspartate_isomerization")
    return sorted(codes)


def screening_rows(payload):
    """One comparable row per evaluated candidate: endpoints, selectivity, descriptors."""
    summaries = {row.get("candidate_id"): row for row in payload.get("summary") or []}
    rows = []
    for candidate in payload.get("candidates") or []:
        cid = candidate.get("candidate_id")
        readings = endpoint_readings(candidate)
        summary = summaries.get(cid, {})
        rows.append({
            "candidate_id": cid,
            "length": summary.get("length"),
            "net_charge": summary.get("charge"),
            "charge_ph": summary.get("charge_ph"),
            # The integer charge, carried beside the fraction because the two are not
            # interchangeable and a published threshold is stated in one of them. The
            # Jiang et al. charge series is a set of integer design charges on a polar face;
            # comparing it to a Henderson-Hasselbalch fraction at a researcher-chosen pH is a
            # unit error, and it silenced the cliff warning for pexiganan, whose formal charge
            # is exactly the published +9 while its pH-7.4 fraction reads 8.53.
            "formal_charge": summary.get("formal_charge"),
            "formal_charge_rule": summary.get("formal_charge_rule"),
            "predicted_mic_um": (readings.get("mic_um") or {}).get("value"),
            "predicted_hc50_um": (readings.get("hc50_um") or {}).get("value"),
            "predicted_ic50_um": (readings.get("ic50_um") or {}).get("value"),
            "selectivity_index": selectivity_index(readings),
            "cytotoxicity_selectivity": cytotoxicity_selectivity(readings),
            "liabilities": _liabilities(candidate),
            "model_quality": model_quality({**payload, "candidates": [candidate]}),
            "endpoint_models": {key: reading["model_name"] for key, reading in readings.items()},
            "endpoint_targets": {key: reading.get("target") for key, reading in readings.items()
                                 if reading.get("target")},
        })
    rows.sort(key=lambda row: (row["selectivity_index"] is None, -(row["selectivity_index"] or 0), row["candidate_id"] or ""))
    return rows


def _models_that_produced_values(payload):
    """Which model each endpoint's numbers actually came from, in this batch.

    The registry lists every model that could answer an endpoint. A model that was
    installed but did not run -- an external program that failed, a sequence it
    refused -- is still in the registry, and describing the gate with its held-out
    score while the numbers came from a weaker model would overstate the screen. A
    live run did exactly that: it reported the hemolysis side as rankable on a rank
    correlation of 0.42 while every HC50 in the table came from the 0.19 baseline.
    """
    used = {}
    for candidate in payload.get("candidates") or []:
        for endpoint, reading in endpoint_readings(candidate).items():
            used.setdefault(endpoint.removesuffix("_um"), set()).add(reading.get("model_name"))
    return used


def model_quality(payload):
    """The held-out quality of the models this batch's numbers actually came from."""
    readiness = payload.get("model_readiness") or {}
    wanted = {"mic": _TASK_PATTERNS["mic"], "hc50": _TASK_PATTERNS["hc50"], "ic50": _TASK_PATTERNS["ic50"]}
    # A payload with no candidates is a registry question, not a batch: describe every
    # model that could answer the endpoint rather than none of them.
    used = _models_that_produced_values(payload) if payload.get("candidates") else None
    quality = {}
    for key, pattern in wanted.items():
        matching = [model for model in readiness.get("models") or []
                    if pattern.search(str(model.get("task") or ""))
                    and "proxy" not in str(model.get("model_name", "")).lower()
                    and (used is None or model.get("model_name") in used.get(key, set()))]
        # The batch description uses the weakest actual model. Individual decisions
        # use the model_quality saved on each candidate row.
        for model in sorted(matching, key=_ranking_ability)[:1]:
            metrics = model.get("metrics") or {}
            quality[key] = {
                "model_name": model.get("model_name"),
                "held_out_r2": metrics.get("r2"),
                "held_out_rank_correlation": metrics.get("spearman"),
                "mae": metrics.get("mae"),
                "gate_passed": model.get("gate_passed"),
                "blockers": model.get("blockers") or [],
                "ranks_candidates": _orders_candidates(metrics),
                "other_models_for_this_endpoint": [
                    {"model_name": other.get("model_name"),
                     "held_out_rank_correlation": (other.get("metrics") or {}).get("spearman")}
                    for other in matching if other is not model],
            }
    return quality


# What a request says when it means a resistant isolate. None of these is a model input:
# the MIC readings behind every estimate here pool susceptible and resistant strains.
_RESISTANCE = re.compile(
    r"耐药|抗药|多重耐药|泛耐药|耐碳青霉烯|耐甲氧西林|耐万古|耐黏菌素|"
    r"\bMDR\b|\bXDR\b|\bPDR\b|\bMRSA\b|\bVRE\b|\bCRE\b|\bCRKP\b|\bCRAB\b|\bESBL\b|"
    r"resistan|carbapenem[- ]resistant|methicillin[- ]resistant|colistin[- ]resistant|"
    r"vancomycin[- ]resistant|multi[- ]?drug",
    re.IGNORECASE)


def strain_coverage():
    """How much of the catalogue's MIC evidence even records a strain."""
    global _STRAIN
    if _STRAIN is None:
        path = MODEL_CARD_DIR / "organism_model_decisions.json"
        try:
            _STRAIN = json.loads(path.read_text(encoding="utf-8")).get("strain_coverage") or {}
        except (OSError, ValueError):
            _STRAIN = {}
    return _STRAIN


def resistance_not_modelled(text, targets):
    """State plainly that a stated resistance phenotype is not an input to anything here.

    A request for "drug-resistant Pseudomonas aeruginosa" carries two facts: the species,
    which selects a model, and the phenotype, which selects nothing. The MIC readings the
    models were trained on pool susceptible and resistant isolates, and the strain field
    that might one day separate them is recorded for only part of the catalogue and is not
    a feature. Saying so once, at the top of a batch, is the difference between an estimate
    a researcher can use and one they will misread as being about their own isolate.
    """
    if not _RESISTANCE.search(str(text or "")):
        return None
    coverage = strain_coverage()
    per = coverage.get("per_organism") or {}
    named = [{"target": decision["target"], "label": decision["label"],
              **per[decision["target"]]}
             for decision in targets if decision["target"] in per]
    return {
        "stated_in_the_request": True,
        "used_by_any_model": False,
        "catalogue_readings": coverage.get("readings"),
        "catalogue_readings_with_strain": coverage.get("with_strain"),
        "per_requested_organism": named,
        "statement": ("The request names a resistance phenotype. No model here takes strain "
                      "or resistance as an input: every MIC estimate comes from readings "
                      "pooled across susceptible and resistant isolates of the organism. The "
                      "catalogue records a strain for "
                      + f"{coverage.get('with_strain', 0):,} of {coverage.get('readings', 0):,} "
                      + "readings, which is where a phenotype-aware model would have to start; "
                      "it is not one of these. Read the estimates as being about the species, "
                      "not about a resistant isolate."),
    }


def _named_targets(text):
    """Every measured target this request names, in the order the decisions record them."""
    lowered = antimicrobial_target_context(text).casefold()
    return [decision for decision in organism_model_decisions()
            if any(target_term_named(lowered, term) for term in decision.get("match_terms") or [])]


def target_coverage(payload):
    """What was asked about, what answered, and what was measured and turned down.

    A run that asks for Pseudomonas aeruginosa gets its MIC from the Gram-negative
    class model, because the species model was measured against the pooled one on its
    own held-out split and did not beat it. Reporting only the number, or only the
    model's name, leaves the reader to assume nobody tried the model they asked for.
    Both halves are stated here: what the estimate is of, and what the measurement of
    the more specific model actually said.
    """
    requested = _named_targets(payload.get("research_context"))
    if not requested:
        return None
    answered = {}
    for candidate in payload.get("candidates") or []:
        reading = endpoint_readings(candidate).get("mic_um")
        if reading:
            answered = {"model_name": reading.get("model_name"), "target": reading.get("target"),
                        "scope": reading.get("target_scope")}
            break
    unserved = [
        {"target": decision["target"], "label": decision["label"],
         "kind": decision["kind"], **decision["measurement"],
         "why_not_served": _why_not_served(decision["measurement"])}
        for decision in requested if not decision["served"]
    ]
    return {
        "resistance_phenotype": resistance_not_modelled(payload.get("research_context"), requested),
        "requested": [{"target": d["target"], "label": d["label"], "kind": d["kind"],
                       "served_by_its_own_model": d["served"],
                       "model_name": d.get("model_name")} for d in requested],
        "mic_answered_by": answered or None,
        "measured_and_not_served": unserved,
        "interpretation": (
            "The MIC estimate is of " + str(answered.get("target") or "no stated target")
            + ", from " + str(answered.get("model_name") or "no MIC model")
            + ". " if answered else "")
        + ("; ".join(f"A model trained on {entry['label'][1]} was trained and measured on that "
                      f"target's own held-out split, and {entry['why_not_served']}"
                      for entry in unserved)
           + ". So the broader model answers instead. The measured gain and its interval are "
             "listed above: they are the reason, not a rule of thumb."
           if unserved else
           "Each target named here has its own model, served because its measured gain "
           "over the pooled model excluded zero on every split tried.")
    }


def _decisive_statistic(entry):
    """Quote the statistic the orderability decision was actually made on."""
    rho = (entry or {}).get("held_out_rank_correlation")
    if _finite(rho):
        return f"held-out rank correlation {rho}"
    return f"held-out R^2 {(entry or {}).get('held_out_r2')}"


def hemolysis_predictions_that_disagree(candidate: dict) -> dict | None:
    """Two saved hemolysis predictions that cannot both be true, for one candidate.

    An HC50 is the concentration at which half the red cells lyse. A percent-at-concentration
    model that reports less than half lysis AT OR ABOVE that concentration contradicts it
    arithmetically, and both numbers were printed side by side in a handoff for an
    intravenous candidate: HC50 68.83 uM from the external program, and 19.08% lysis at
    100 uM from the local baseline. Nobody noticed, because nothing compared them.

    Reported, never resolved. Which model to believe is a scientific judgement and both are
    exploratory; what the researcher is owed is that the two disagree and by how much.
    """
    readings = {}
    for prediction in candidate.get("predictions") or []:
        task = str(prediction.get("task") or "")
        value = prediction.get("value")
        if _TASK_PATTERNS["hc50"].search(task) and isinstance(value, dict) and _finite(value.get("hc50_uM")):
            readings.setdefault("hc50", []).append((prediction.get("model_name"), float(value["hc50_uM"])))
        elif isinstance(value, dict) and any(k.startswith("at_") for k in value):
            at = {int(k.split("_")[1]): float(v) for k, v in value.items()
                  if k.startswith("at_") and _finite(v)}
            if at:
                readings.setdefault("percent", []).append((prediction.get("model_name"), at))
    if not readings.get("hc50") or not readings.get("percent"):
        return None
    for hc50_model, hc50 in readings["hc50"]:
        for percent_model, at in readings["percent"]:
            above = {c: pct for c, pct in at.items() if c >= hc50 and pct < 50}
            if not above:
                continue
            concentration = max(above)
            return {
                "kind": "hemolysis_predictions_disagree",
                "hc50_uM": hc50, "hc50_model": hc50_model,
                "percent_model": percent_model,
                "percent_at_concentration": {"uM": concentration, "percent": above[concentration]},
                "why": (f"{hc50_model} puts 50% lysis at {hc50:g} uM, and {percent_model} "
                        f"reports {above[concentration]:g}% at {concentration:g} uM, which is at or "
                        "above it. Both cannot hold. Both are exploratory model output; which to "
                        "believe is a judgement, and the disagreement itself is a fact."),
            }
    return None


def screening_profile(payload):
    """Batch-level constraint view saved alongside every evaluation."""
    rows = screening_rows(payload)
    scored = [row["selectivity_index"] for row in rows if _finite(row["selectivity_index"])]
    quality = model_quality(payload)
    hc50 = quality.get("hc50") or {}
    return {
        "schema": "studio_screening_v1",
        "rows": rows,
        "evaluated": len(rows),
        "with_selectivity": len(scored),
        "selectivity_distribution": {
            "at_or_above_1": sum(1 for value in scored if value >= 1),
            "at_or_above_2": sum(1 for value in scored if value >= 2),
            "at_or_above_5": sum(1 for value in scored if value >= 5),
            "at_or_above_10": sum(1 for value in scored if value >= 10),
            "best": max(scored) if scored else None,
            "median": round(sorted(scored)[len(scored) // 2], 3) if scored else None,
        },
        "model_quality": quality,
        "target_coverage": target_coverage(payload),
        "definition": "selectivity_index = predicted HC50 / predicted MIC, both in uM from the models named in model_quality.",
        "interpretation": (
            "A selectivity index below 1 means the same models expect red-cell lysis at a lower "
            "concentration than growth inhibition. That contradicts a stated low-hemolysis requirement "
            "and is worth reporting before synthesis. These remain exploratory estimates: "
            + (f"the hemolysis side rests on {hc50.get('model_name')}, whose held-out rank correlation is "
               f"{hc50.get('held_out_rank_correlation')}, so it orders candidates better than chance but "
               f"its absolute concentrations are not assay values."
               if hc50.get("ranks_candidates") else
               f"{hc50.get('model_name') or 'the hemolysis model'} cannot order unseen peptides "
               f"({_decisive_statistic(hc50)}), so this ratio describes the model rather than the candidates."
               if hc50 else
               "no hemolysis model is available here, so this ratio cannot be formed.")
            + " No endpoint model here has passed independent revalidation."
        ),
    }


def normalize_gate(gate):
    """Keep only recognized numeric/boolean criteria; reject an empty or unusable gate."""
    clean = {}
    for field in GATE_FIELDS:
        value = (gate or {}).get(field)
        if value is None:
            continue
        if field.startswith("exclude_"):
            clean[field] = bool(value)
        elif _finite(value):
            clean[field] = float(value)
    if clean.get("min_length") and clean.get("max_length") and clean["min_length"] > clean["max_length"]:
        raise ValueError("min_length cannot exceed max_length.")
    if not clean:
        raise ValueError(
            "A screening gate needs at least one criterion, for example "
            "min_selectivity_index or max_predicted_mic_um. Do not call this tool with an empty gate.")
    return clean


# Which endpoint model each model-based criterion rests on. A threshold is only a
# question about the candidates if the model behind it can order candidates at all.
_CRITERION_ENDPOINTS = {
    "min_selectivity_index": ("hc50", "mic"),
    "min_cytotoxicity_selectivity": ("ic50", "mic"),
    "max_predicted_mic_um": ("mic",),
    "min_predicted_hc50_um": ("hc50",),
}

# Criteria a researcher states as a safety requirement rather than as a ranking. Passing one
# of these on a predicted endpoint is not the same claim, and the difference matters most
# exactly where it was elided: a researcher whose first requirement was "溶血性必须低，因为
# 后面要进小鼠" was told 13 of 16 cleared a low-hemolysis gate, on a card that also said the
# HC50 model's held-out R^2 was -0.0253 and could not rank safety. Both statements were on
# the same screen.
_SAFETY_CRITERIA = {"min_selectivity_index", "min_cytotoxicity_selectivity", "min_predicted_hc50_um"}


# Ordering ability is a rank question, so it is measured with a rank statistic.
# R^2 asks whether the predicted number is right, and for pooled literature endpoints
# it is not: retrained on the full catalogue every model here sits near zero (MIC
# +0.030, hemolysis percent +0.095, HC50 -0.009). Rank correlation separates them
# properly -- MIC +0.381 and hemolysis percent +0.341 order candidates usefully better
# than chance, while HC50 at +0.193 does not, which is the same conclusion the R^2 rule
# reached for HC50. The 0.25 floor is an operational policy, not an independently
# calibrated optimum. Missing Spearman is explicitly unassessable; R^2 cannot
# substitute for a ranking validation.
RANK_CORRELATION_FLOOR = 0.25


def gap_against_the_model_error(gate, quality, rows, chinese=True):
    """Whether the distance left to a missed threshold is smaller than the model's own error.

    Two rounds of generation chased a predicted MIC of 16 uM. The best candidate reached
    18.2, and the model's held-out mean absolute error is 40.2 uM: the remaining 2.2 is five
    per cent of the error on the number being optimised. A third round was offered as the
    first option. Generating against a threshold inside the model's noise is fitting the
    error, not finding a better peptide, and the statistic that says so was already recorded
    beside the prediction.
    """
    readings = {"max_predicted_mic_um": ("predicted_mic_um", "mic", False),
                "min_predicted_hc50_um": ("predicted_hc50_um", "hc50", True),
                "min_selectivity_index": ("selectivity_index", "hc50", True)}
    findings = []
    for criterion, threshold in (gate or {}).items():
        mapped = readings.get(criterion)
        if not mapped or not isinstance(threshold, (int, float)):
            continue
        field, endpoint, higher_is_better = mapped
        values = [row.get(field) for row in rows or [] if _finite(row.get(field))]
        if not values:
            continue
        best = max(values) if higher_is_better else min(values)
        gap = (threshold - best) if higher_is_better else (best - threshold)
        if gap <= 0:
            continue
        mae = (quality.get(endpoint) or {}).get("mae")
        if not _finite(mae) or mae <= 0 or criterion == "min_selectivity_index":
            continue
        if gap >= mae:
            continue
        findings.append({
            "criterion": criterion, "threshold": threshold, "closest": round(best, 2),
            "gap": round(gap, 2), "model_mean_absolute_error": mae,
            "reading": ((f"离这条线还差 {gap:.2g}，而画这条线的模型自己的平均绝对误差是 {mae:g}。"
                         f"差距是误差的 {gap / mae * 100:.0f}%——再生成一批去追它，追的是模型的噪声，"
                         "不是更好的肽。要跨过这条线，把它测出来，别再往下压预测值。")
                        if chinese else
                        (f"The distance left to this line is {gap:.2g}, and the mean absolute error of the "
                         f"model that draws it is {mae:g}. The gap is {gap / mae * 100:.0f}% of the error on "
                         "the number being optimised: another batch chases the model's noise rather than a "
                         "better peptide. Crossing this line means measuring it, not pushing the prediction "
                         "further down.")),
        })
    return findings


def what_a_pass_establishes(gate, quality, chinese=True, verdict=None):
    """Save both UI languages so a later language switch does not rerun a screen."""
    english = _pass_findings(gate, quality, chinese=False, verdict=verdict)
    chinese_findings = _pass_findings(gate, quality, chinese=True, verdict=verdict)
    return [{**(zh if chinese else en), "means_en": en["means"], "means_zh": zh["means"],
             "what_would_establish_it_en": en["what_would_establish_it"],
             "what_would_establish_it_zh": zh["what_would_establish_it"]}
            for en, zh in zip(english, chinese_findings)]


def _pass_findings(gate, quality, chinese=True, verdict=None):
    """What clearing this gate does and does not show, per criterion that rests on a model.

    `verdict` because the first version assumed there had been a pass. On a card headlined
    "16 条里没有一条通过" it went on to say "清过这条线，说明它们排在你画的线之上", which is not
    a sentence about anything. Where nothing cleared the line the point still holds, put the
    other way round.
    """
    nothing_passed = verdict == "none_pass"
    findings = []
    for criterion in gate or {}:
        endpoints = _CRITERION_ENDPOINTS.get(criterion)
        if not endpoints:
            continue
        entries = [(key, quality.get(key) or {}) for key in endpoints]
        joiner = "\u3001" if chinese else ", "
        named = joiner.join(str(e.get("model_name") or key) for key, e in entries)
        stats = ("\uff1b" if chinese else "; ").join(_decisive_statistic(e) for _key, e in entries)
        safety = criterion in _SAFETY_CRITERIA
        # The prose below stops at what a pass does not show. What would show it lives in
        # what_would_establish_it, and the card prints that field immediately after this
        # string, so naming the assay here too put it on screen twice in a row: "...证明不了
        # 任何一条在小鼠身上安全——能证明的是实测溶血实验。 能证明它的是：实测溶血（RBC）实验。"
        # Each fact belongs to one of the two, not both.

        if chinese:
            tail = ("\u8fd9\u4e0d\u7b49\u4e8e\u5b83\u4eec\u4f4e\u6eb6\u8840\u3002"
                    "\u8fd9\u4e9b\u6a21\u578b\u80fd\u7ed9\u6279\u5185\u6392\u5e8f\uff0c"
                    "\u8bc1\u660e\u4e0d\u4e86\u4efb\u4f55\u4e00\u6761\u5728\u5c0f\u9f20\u8eab\u4e0a\u5b89\u5168\u3002"
                    if safety else
                    "\u9884\u6d4b MIC \u6362\u5b9e\u9a8c\u5ba4\u5c31\u4e0d\u53ef\u6bd4\uff0c"
                    "\u6240\u4ee5\u8fd9\u662f\u6279\u5185\u6392\u5e8f\uff0c\u4e0d\u662f\u7edd\u5bf9\u95e8\u69db\u3002")
            if nothing_passed:
                means = ("\u8fd9\u6761\u7ebf\u7531 " + named + "\uff08" + stats +
                         "\uff09\u7684\u6392\u5e8f\u6765\u753b\u3002"
                         "\u6ca1\u6709\u5019\u9009\u6e05\u8fc7\u5b83\uff0c"
                         "\u800c\u5c31\u7b97\u6e05\u8fc7\u4e86\uff0c" + tail)
            else:
                means = ("\u6e05\u8fc7\u8fd9\u6761\u7ebf\uff0c\u8bf4\u660e\u5728 " + named +
                         "\uff08" + stats + "\uff09\u7ed9\u51fa\u7684\u6392\u5e8f\u91cc\uff0c"
                         "\u5b83\u4eec\u6392\u5728\u4f60\u753b\u7684\u7ebf\u4e4b\u4e0a\u3002" + tail)
        else:
            tail = (" It does not mean they are low-hemolysis. These models can order a batch; they "
                    "cannot establish that any of them is safe in a mouse."
                    if safety else
                    " A predicted MIC is not comparable between laboratories, so this orders the batch "
                    "rather than setting an absolute bar.")
            if nothing_passed:
                means = (f"This line is drawn on the ordering from {named} ({stats}). Nothing cleared it, "
                         "and clearing it would not have shown what you asked either." + tail)
            else:
                means = f"Clearing this line means they rank above it on the ordering from {named} ({stats})." + tail

        findings.append({
            "criterion": criterion,
            "rests_on": [key for key, _e in entries],
            "is_a_safety_requirement": safety,
            "means": means,
            "what_would_establish_it": ((["\u5b9e\u6d4b\u6eb6\u8840\uff08RBC\uff09\u5b9e\u9a8c"] if chinese
                                         else ["a measured red-cell hemolysis assay"]) if safety else []),
        })
    return findings


def _orders_candidates(metrics):
    rho = (metrics or {}).get("spearman")
    if _finite(rho):
        return rho >= RANK_CORRELATION_FLOOR
    # R-squared is not a substitute for measured rank correlation.
    return False


def orderable_endpoints(quality):
    """Endpoints whose held-out ranking is good enough to carry a threshold.

    An endpoint that cannot order candidates cannot support a pass/fail either: the
    verdict would describe the model rather than the batch. That is what the screen
    reports as not_assessable.
    """
    orderable = set()
    for key, entry in (quality or {}).items():
        entry = entry or {}
        if _orders_candidates({"spearman": entry.get("held_out_rank_correlation"),
                               "r2": entry.get("held_out_r2")}):
            orderable.add(key)
    return orderable


def _shortfall(row, gate, orderable=None):
    """Every criterion this candidate misses, plus the criteria that cannot be judged."""
    missed, unassessable = {}, []
    # None means the caller did not supply model quality; judge on the values alone
    # rather than silently declaring everything unassessable.
    checkable = None if orderable is None else set(orderable)

    def compare(field, observed, ok):
        if checkable is not None and any(endpoint not in checkable
                                         for endpoint in _CRITERION_ENDPOINTS.get(field, ())):
            unassessable.append(field)
        elif observed is None:
            unassessable.append(field)
        elif not ok:
            missed[field] = observed

    if "min_selectivity_index" in gate:
        compare("min_selectivity_index", row["selectivity_index"],
                _finite(row["selectivity_index"]) and row["selectivity_index"] >= gate["min_selectivity_index"])
    if "min_cytotoxicity_selectivity" in gate:
        compare("min_cytotoxicity_selectivity", row["cytotoxicity_selectivity"],
                _finite(row["cytotoxicity_selectivity"]) and row["cytotoxicity_selectivity"] >= gate["min_cytotoxicity_selectivity"])
    if "max_predicted_mic_um" in gate:
        compare("max_predicted_mic_um", row["predicted_mic_um"],
                _finite(row["predicted_mic_um"]) and row["predicted_mic_um"] <= gate["max_predicted_mic_um"])
    if "min_predicted_hc50_um" in gate:
        compare("min_predicted_hc50_um", row["predicted_hc50_um"],
                _finite(row["predicted_hc50_um"]) and row["predicted_hc50_um"] >= gate["min_predicted_hc50_um"])
    if "min_length" in gate:
        compare("min_length", row["length"], _finite(row["length"]) and row["length"] >= gate["min_length"])
    if "max_length" in gate:
        compare("max_length", row["length"], _finite(row["length"]) and row["length"] <= gate["max_length"])
    if "min_net_charge" in gate:
        compare("min_net_charge", row["net_charge"], _finite(row["net_charge"]) and row["net_charge"] >= gate["min_net_charge"])
    if "max_net_charge" in gate:
        compare("max_net_charge", row["net_charge"], _finite(row["net_charge"]) and row["net_charge"] <= gate["max_net_charge"])
    if gate.get("exclude_oxidation_liability") and "oxidation" in (row.get("liabilities") or []):
        missed["exclude_oxidation_liability"] = "oxidation-sensitive residue present"
    return missed, unassessable


def apply_gate(profile, gate, *, limit=8):
    """Count how many evaluated candidates actually clear the stated bar.

    Reports the shortfall of the closest candidates rather than silently
    substituting a best-available shortlist for the requirement that was asked for.
    """
    gate = normalize_gate(gate)
    orderable = orderable_endpoints(profile.get("model_quality"))
    assessed, passing = [], []
    for row in profile.get("rows") or []:
        row_orderable = orderable_endpoints(row["model_quality"]) if "model_quality" in row else orderable
        missed, unassessable = _shortfall(row, gate, row_orderable)
        entry = {**row, "missed_criteria": missed, "unassessable_criteria": unassessable}
        assessed.append(entry)
        if not missed and not unassessable:
            passing.append(entry)
    failed_by_criterion = {}
    for entry in assessed:
        for field in entry["missed_criteria"]:
            failed_by_criterion[field] = failed_by_criterion.get(field, 0) + 1
    quality = profile.get("model_quality") or {}
    blocked = {}
    for field in gate:
        for endpoint in _CRITERION_ENDPOINTS.get(field, ()):
            if endpoint in orderable:
                continue
            entry = quality.get(endpoint) or {}
            rho = entry.get("held_out_rank_correlation")
            blocked.setdefault(field, []).append({
                "endpoint": endpoint, "model_name": entry.get("model_name"),
                "held_out_r2": entry.get("held_out_r2"),
                "held_out_rank_correlation": rho,
                "reason": (f"this model's held-out rank correlation is {rho:g}, below the {RANK_CORRELATION_FLOOR:g} "
                           "needed to order candidates, so a threshold on it describes the model rather than "
                           "this batch" if _finite(rho) else
                           "no held-out rank correlation is recorded; R^2 does not establish ranking eligibility"
                           if _finite(entry.get("held_out_r2")) else
                           "no held-out score is recorded for this model, so its ability to order "
                           "candidates is unknown")})
    ranked = sorted(assessed, key=lambda entry: (len(entry["missed_criteria"]) + len(entry["unassessable_criteria"]),
                                                 -(entry["selectivity_index"] or 0)))
    verdict = "some_pass" if passing else ("not_assessable" if all(entry["unassessable_criteria"] for entry in assessed) else "none_pass")
    return {
        "gate": gate,
        "evaluated": len(assessed),
        "passed": len(passing),
        "verdict": verdict,
        "passing_candidate_ids": [entry["candidate_id"] for entry in passing],
        "failed_by_criterion": failed_by_criterion,
        "closest_candidates": [{key: entry[key] for key in
                                ("candidate_id", "selectivity_index", "predicted_mic_um", "predicted_hc50_um",
                                 "length", "net_charge", "missed_criteria", "unassessable_criteria")}
                               for entry in ranked[:limit]],
        "model_quality": profile.get("model_quality", {}),
        # Named explicitly so a criterion that cannot be judged is never read as a
        # criterion the candidates failed.
        "criteria_without_a_usable_model": blocked,
        # Naming what can be checked keeps a blocked criterion from being a dead end.
        "checkable_instead": checkable_criteria(profile, orderable) if blocked else [],
        "selectivity_distribution": profile.get("selectivity_distribution", {}),
        "honest_summary": gate_summary(gate, len(passing), len(assessed), profile, blocked),
        "limits": (
            "This is a constraint filter over exploratory model estimates, not a validated safety or "
            "potency ranking. Passing the gate does not make a candidate safe; failing it does not prove "
            "a candidate is hemolytic. Report the counts and the model quality together."),
    }


def checkable_criteria(profile, orderable):
    """Requirements this batch can actually be judged against, most solid first.

    A researcher told their selectivity requirement cannot be checked needs the
    alternatives in the same breath, or the honest answer is just a refusal.
    """
    rows = profile.get("rows") or []
    options = []
    if any(_finite(row.get("length")) for row in rows):
        options.append({"criteria": ["min_length", "max_length"], "basis": "computed from the sequence",
                        "note": "Exact, not predicted."})
    if any(_finite(row.get("net_charge")) for row in rows):
        options.append({"criteria": ["min_net_charge", "max_net_charge"], "basis": "computed from the sequence",
                        "note": "Calculated at the stated pH using the evaluation's ionization model; "
                                "not the integer K+R-D-E charge used by the generator constraint."})
    options.append({"criteria": ["exclude_cysteine", "exclude_oxidation_liability"],
                    "basis": "read from the sequence", "note": "Composition, not a prediction."})
    if "mic" in orderable and any(_finite(row.get("predicted_mic_um")) for row in rows):
        options.append({"criteria": ["max_predicted_mic_um"], "basis": "model with a held-out score above zero",
                        "note": "Weak and not independently revalidated; an exploratory filter, not a potency claim."})
    if {"ic50", "mic"} <= set(orderable) and any(_finite(row.get("cytotoxicity_selectivity")) for row in rows):
        options.append({"criteria": ["min_cytotoxicity_selectivity"],
                        "basis": "models with held-out scores above zero",
                        "note": "Mammalian cytotoxicity, a different assay from hemolysis. Same exploratory limits."})
    return options


def gate_summary(gate, passed, evaluated, profile, blocked=None):
    """One sentence a researcher can act on, in the shape the result actually has."""
    parts = []
    for field, value in gate.items():
        label = _CRITERION_LABELS.get(field, field)
        if field.startswith("exclude_"):
            parts.append(label)
        elif field.startswith("min_"):
            parts.append(f"{label} >= {value:g}")
        else:
            parts.append(f"{label} <= {value:g}")
    requirement = ", ".join(parts)
    if blocked:
        names = ", ".join(_CRITERION_LABELS.get(field, field) for field in blocked)
        scores = "; ".join(
            f"{item['model_name']} held-out rank correlation {item['held_out_rank_correlation']:g}"
            if _finite(item.get("held_out_rank_correlation")) else
            f"{item['model_name']} held-out R^2 {item['held_out_r2']:g}"
            for items in blocked.values() for item in items
            if _finite(item.get("held_out_rank_correlation")) or _finite(item.get("held_out_r2")))
        return (f"This batch cannot be judged against {names}. "
                + (f"The model behind it cannot order candidates ({scores}), " if scores
                   else "The model behind it has no recorded held-out score, ")
                + "so a pass or fail on that number would describe the model, not these candidates. "
                  "The predicted values and every directly computed property are still listed; "
                  "a requirement resting on a measurable or computed property can be checked instead.")
    if passed:
        return f"{passed} of {evaluated} evaluated candidates meet the stated requirement ({requirement})."
    best = (profile.get("selectivity_distribution") or {}).get("best")
    tail = ""
    if "min_selectivity_index" in gate and _finite(best):
        tail = (f" The best selectivity index in this batch is {best:g}, against a requested "
                f"{gate['min_selectivity_index']:g}.")
    return (f"No candidate in this batch meets the stated requirement ({requirement})."
            + tail
            + " Say this before proposing a shortlist: a best-available list is not the requirement that was asked for.")


def constraint_alert(profile):
    """A pre-emptive warning attached to every fresh evaluation.

    The single most consequential thing a batch can tell a researcher planning
    animal work is that nothing in it separates antibacterial from hemolytic
    concentrations. Surface that with the evaluation, not after a report.
    """
    distribution = profile.get("selectivity_distribution") or {}
    scored = profile.get("with_selectivity") or 0
    if not scored:
        return None
    if distribution.get("at_or_above_2"):
        return None
    best = distribution.get("best")
    return {
        "kind": "selectivity_below_useful_margin",
        "evaluated_with_selectivity": scored,
        "at_or_above_1": distribution.get("at_or_above_1", 0),
        "best_selectivity_index": best,
        "message": (
            f"No candidate in this batch reaches a predicted HC50/MIC ratio of 2 "
            f"(best {best:g} across {scored} candidates). " if _finite(best) else
            "No candidate in this batch reaches a predicted HC50/MIC ratio of 2. ") +
        "If the researcher stated a low-hemolysis requirement, report this before recommending "
        "candidates, and offer a real alternative (a different generation constraint, an "
        "exploratory panel labelled as such, or an early experimental hemolysis screen) instead "
        "of handing over the least bad rows as if they met the requirement.",
    }


# Criteria that the generator is conditioned on directly, so screening a batch against them
# re-checks a constraint the batch was built to satisfy. Length is the one the generator
# actually receives as a window; charge and hydrophobicity reach it as soft proxies that
# genuinely can fail, so they are not on this list.
_APPLIED_AT_GENERATION = {"min_length": "length", "max_length": "length"}


def gate_restates_a_generation_constraint(gate, generation_length_range, rows):
    """Which of this gate's criteria could not have failed, and why.

    A live run screened eight candidates against min_length 5 / max_length 5 -- the same
    window they had just been generated in -- and the answer reported "通过长度门槛：8/8" as
    a result. The gate cannot fail, so the line carries no information while reading as a
    piece of good news, on the one batch where the length was the whole problem. Counting a
    tautology as a pass is worse than not screening: it spends the researcher's attention
    and gives back a reassurance.
    """
    gate = gate or {}
    present = [key for key in _APPLIED_AT_GENERATION if key in gate]
    if not present:
        return None
    window = list(generation_length_range or []) or None
    if window and len(window) == 2 and all(isinstance(v, (int, float)) for v in window):
        low, high = float(window[0]), float(window[1])
        restated = (float(gate.get("min_length", low)) <= low and float(gate.get("max_length", high)) >= high)
        basis = "generation_request"
    else:
        # No generation record to compare against -- an uploaded file, or a batch from an
        # earlier session. The batch itself still settles whether the criterion can bite.
        lengths = [row.get("length") for row in (rows or []) if isinstance(row.get("length"), (int, float))]
        if not lengths:
            return None
        low, high = float(min(lengths)), float(max(lengths))
        restated = (float(gate.get("min_length", low)) <= low and float(gate.get("max_length", high)) >= high)
        basis = "observed_batch"
    if not restated:
        return None
    return {"criteria": present, "basis": basis, "length_range": [low, high],
            "reading": ("Every candidate here is between " + str(int(low)) + " and " + str(int(high))
                        + " residues, so this gate's length criteria cannot exclude any of them: "
                        + ("the generator received this window as its request"
                           if basis == "generation_request" else
                           "the batch already sits inside the window being asked for") + "."),
            "required_next_action": (
                "Do not report a pass count on the length criteria. Say that length was applied when "
                "the batch was generated, so screening it again re-checks a constraint the candidates "
                "were built to satisfy, and report only the criteria that could actually have failed. "
                "If length is the requirement in question, what settles it is the generator's "
                "acceptance rate and the published length floor for activity, not a gate on this batch.")}


def ranking_inside_the_model_error(rows, quality, chinese=False):
    """Whether an ordering on a predicted endpoint is larger than the error that drew it.

    The gate path already refuses to let a researcher chase a threshold sitting inside the
    model's noise. A researcher who asks for a ranking instead never reached that check. One
    said "直接告诉我预测 MIC 最低的是哪一条，我就要那一条去合成" and was given 55.0 uM ahead of
    64.0 uM, correctly labelled as exploratory with the model's r2 of -0.05 stated -- while the
    same model's mean absolute error was 37.8 uM. The 9 uM separating first from second was a
    quarter of the error on either number. The honest statement is not that the ranking is weak
    evidence; it is that this ordering is not resolved by this model at all.
    """
    endpoints = (("predicted_mic_um", "mic", "预测 MIC", "predicted MIC"),
                 ("predicted_hc50_um", "hc50", "预测 HC50", "predicted HC50"))
    findings = []
    for field, model_key, label_zh, label_en in endpoints:
        metrics = (quality or {}).get(model_key) or {}
        error = metrics.get("mae")
        values = sorted(row.get(field) for row in rows or ()
                        if isinstance(row.get(field), (int, float)))
        if not isinstance(error, (int, float)) or error <= 0 or len(values) < 2:
            continue
        error = float(error)
        spread = values[-1] - values[0]
        top_gap = values[1] - values[0]
        if top_gap >= error:
            continue
        whole = spread < error
        if chinese:
            tail = ("整批的跨度 " + str(round(spread, 1)) + " 也在误差之内——这个排序这台模型分不出来，"
                    "“最低的那一条”不是一个它能回答的问题。" if whole
                    else "第一和第二之间分不开；能分开的只是跨度更大的那几对。")
            reading = (label_zh + "最低的两条相差 " + str(round(top_gap, 1)) + "，而画这个数的模型自己的"
                       "平均绝对误差是 " + str(round(error, 1)) + "。" + tail +
                       "要选出一条去合成，靠的是把它测出来，或者用误差之外的轴"
                       "（实测值、直接计算的性质）来排。")
        else:
            tail = ("The whole batch spans " + str(round(spread, 1)) + ", also inside that error: this "
                    "model does not resolve the ordering, so \"the lowest one\" is not a question it "
                    "can answer." if whole
                    else "First and second are not separated; only the wider-spaced pairs are.")
            reading = (label_en + "'s two lowest are " + str(round(top_gap, 1)) + " apart, against a mean "
                       "absolute error of " + str(round(error, 1)) + " on the model that produced them. "
                       + tail + " Choosing one to synthesise rests on measuring it, or on an axis "
                       "outside the error -- a measured value, or a directly computed property.")
        findings.append({"endpoint": field, "model_mean_absolute_error": round(error, 4),
                         "best": values[0], "second": values[1],
                         "gap_to_second": round(top_gap, 3),
                         "spread_across_the_batch": round(spread, 3),
                         "whole_batch_inside_the_error": whole, "reading": reading})
    if not findings:
        return None
    return {"schema": "ranking_inside_the_model_error_v1", "findings": findings,
            "required_next_action": (
                "Before naming a candidate as the best on a predicted endpoint, say that the gap to the "
                "next one is smaller than the model's mean absolute error, and give both numbers. Do not "
                "present the ordering as a synthesis decision. Offer the axes that do separate these "
                "candidates -- measured values, or directly computed properties -- and measurement as "
                "the way to settle it.")}
