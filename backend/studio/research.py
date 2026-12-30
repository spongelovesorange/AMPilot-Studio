"""Durable scientific work products for the conversational agent.

Reuses the existing AMP-Select, descriptor, evidence, and formulation engines.
None of these operations advances a workflow or adopts a scientific decision.
"""
from __future__ import annotations

import hashlib
import copy

from amp.tools.sequence_utils import PI_SEARCH_CEILING
import json
import re
from typing import Any

from runtime.studio_store import Conflict, uid
from studio.candidates import sequence_rows
from studio.files import redacted, redact_known_sequences
from runtime.deliverable_language import is_chinese, research_card

# What the antimicrobial-peptide literature conventionally means by "cationic": net charge of
# about +2 or more, with the usual designed range running to roughly +9. These are reported to
# the researcher as conventions, never applied as a threshold they set, and they only ever
# downgrade a "pass" to "marginal" -- nothing here rejects a candidate on them.
CONVENTIONAL_CATIONIC_FLOOR = {"positive": 2.0, "high_positive": 4.0}


def cysteine_constraint_check(cys_bin: str, sequence: str) -> dict | None:
    """Verify a cysteine condition in whichever direction it was stated.

    none and low are ceilings; high is a floor, and the floor was the one the map
    {"none": 0, "low": 1} returned None for -- so a batch generated for disulfide-rich peptides
    was verified against nothing at all. A researcher who had watched linear peptides vanish
    from serum in thirty minutes asked for two disulfide pairs and received four candidates
    with no cysteine and none that could form one. The comment that was already here says it:
    a condition nothing verifies means nothing. It had been written for the ceilings.

    The floor is two because one cysteine cannot pair with itself, which is arithmetic rather
    than a convention. Whether the pair forms is folding, and that is an experiment; what is
    reported here is the count and the positions.
    """
    ceiling = {"none": 0, "low": 1}.get(cys_bin)
    floor = {"high": 2}.get(cys_bin)
    if ceiling is None and floor is None:
        return None
    count = sequence.count("C")
    positions = [i + 1 for i, aa in enumerate(sequence) if aa == "C"]
    if ceiling is not None:
        check = {"constraint": "cysteine exclusion", "requested": ceiling, "observed": count,
                 "status": "pass" if count <= ceiling else "mismatch"}
        if count >= 2:
            check["note"] = ("两个及以上半胱氨酸意味着可能成二硫键，而大肠杆菌细胞质是还原环境，"
                             "二硫键在里面基本形不成——走细胞质表达时，拿到的不会是设计的那个折叠态。")
        return check
    check = {"constraint": "cysteine pairs", "requested_at_least": floor, "observed": count,
             "possible_pairs": count // 2, "positions": positions,
             "status": "pass" if count >= floor else "mismatch",
             "note": ("这一批是按富含半胱氨酸生成的。这里报的是序列里实际有几个半胱氨酸、"
                      "最多能成几对——不是说它们一定成对，折叠要靠实验确认。")}
    if count < floor:
        check["note"] = (f"按富含半胱氨酸生成，实际只有 {count} 个，连一对二硫键都形不成。"
                         "如果骨架稳定性是硬条件，这一条不满足它。")
    elif any(b - a == 1 for a, b in zip(positions, positions[1:])):
        # Adjacent cysteines do form disulfides, in an eight-membered ring that is strained and
        # rare, and they are not what stabilises a scaffold. One batch came back with its only
        # two cysteines side by side at 20 and 21, which counted as a pair.
        check["status"] = "marginal"
        check["note"] = ("半胱氨酸相邻（位置 " + "、".join(str(x) for x in positions) + "）。"
                         "相邻半胱氨酸之间的二硫键是八元环，张力高、在天然蛋白里罕见，"
                         "不是用来稳定骨架的那种配对。这里按位置报出来，不替你否决它。")
    return check


def _active(store, task_id):
    if not store.active(task_id):
        raise Conflict("Task stopped. Continue from your latest direction.")


def _value(metrics, key):
    row=metrics.get(key,{})
    return row.get("value") if isinstance(row,dict) else None


_ENDPOINT_PATTERNS = {
    "MIC": re.compile(r"\bMIC\b|minimum inhibitory", re.IGNORECASE),
    "HC50": re.compile(r"\bHC50\b|hemolysis", re.IGNORECASE),
    "IC50": re.compile(r"\bIC50\b|cytotox", re.IGNORECASE),
}


# Every prediction this helper can return is in micromolar: MIC from the uM model, HC50 from
# value['hc50_uM'], IC50 from 'ic50_uM'. A reading in ug/mL is therefore not comparable to it
# without the peptide's actual molecular form.
MICROMOLAR = re.compile(r"^\s*(?:u|µ|μ)\s*M\s*$|^\s*micromolar\s*$|^\s*(?:u|µ|μ)mol\s*/\s*[lL]\s*$", re.IGNORECASE)
# Mass per volume, which converts to uM given the peptide's free-base mass. ppm is deliberately
# NOT here: it equals ug/mL only if the solution density is exactly 1.000 g/mL, and a reading
# whose unit does not state its own basis should not be silently given one.
MASS_PER_VOLUME = re.compile(r"^\s*(?:u|µ|μ|mc)g\s*/\s*m\s*[lL]\s*$|^\s*mg\s*/\s*[lL]\s*$", re.IGNORECASE)


def matched_predicted_value(endpoint, trained_predictions):
    """Find the trained-model prediction matching a measured endpoint, for
    the fold-difference note attached alongside a real wetlab reading.

    This pipeline's per-task output shapes are not uniform (predictors.py):
    a plain float for MIC, HC50 nested under value['hc50_uM'], IC50 as a
    sibling 'ic50_uM' key rather than in 'value' at all. A naive `.get('value')`
    would silently compare a measured HC50 against a hemolysis *risk score*
    instead of an HC50 concentration, or a measured IC50 against nothing.
    Returns None -- never a best guess -- when no matching, correctly-shaped
    prediction exists for that endpoint.
    """
    endpoint_text = str(endpoint or "")
    for output in trained_predictions or []:
        task_text = str(output.get("task") or output.get("prediction_type") or "")
        if _ENDPOINT_PATTERNS["MIC"].search(endpoint_text) and _ENDPOINT_PATTERNS["MIC"].search(task_text):
            value = output.get("value")
            if isinstance(value, (int, float)):
                return value
        if _ENDPOINT_PATTERNS["HC50"].search(endpoint_text) and _ENDPOINT_PATTERNS["HC50"].search(task_text):
            value = output.get("value")
            if isinstance(value, dict) and isinstance(value.get("hc50_uM"), (int, float)):
                return value["hc50_uM"]
        if _ENDPOINT_PATTERNS["IC50"].search(endpoint_text) and _ENDPOINT_PATTERNS["IC50"].search(task_text):
            if isinstance(output.get("ic50_uM"), (int, float)):
                return output["ic50_uM"]
    return None


def free_base_mass_da(summary_row=None, method=None):
    """The neutral average mass of the free peptide, from the one place that defines it.

    `standard_linear_formula.neutral_average_mass` is the authoritative value -- it is what
    `average_mass_da` on the summary row is set from, with the provenance string "Neutral mass
    from standard linear peptide elemental formula; free N/C termini, no adducts or
    counterions." Two shapes reach this function (an already-corrected summary row at display
    time, the raw method section at evaluation time) and both resolve to that same number, so
    the conversion cannot differ between the stored row and the rendered one.

    Three fields are deliberately NOT consulted. `legacy_mass_feature_da` carries an extra
    water and says so. `estimated_molecular_weight` is where that water came from. And plain
    `mass_da` is only equal to the corrected value in payloads where the correction ran, so
    reading it would silently reintroduce the legacy mass on older records.
    """
    if method:
        formula = _value(method, "standard_linear_formula") or {}
        value = formula.get("neutral_average_mass")
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    if summary_row:
        value = summary_row.get("average_mass_da")
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None


def annotate_measurements_with_predictions(measurements, trained_predictions,
                                           free_base_mass_da=None):
    """Attach the matching trained prediction (if any) to each measurement,
    so a real reading and the prediction it can be checked against travel
    together -- the researcher sees the fold-difference without having to
    cross-reference two separate tables, and a large gap is flagged as
    exactly that (a gap to look into), never as the measurement being wrong.

    A live candidate table once read "MIC =64 ug/mL · 9.69x from the predicted value" by
    dividing 64 ug/mL by 6.6 uM. For that peptide's mass the reading is about 26 uM, so the
    real gap was roughly fourfold. The fix at the time was to refuse the comparison, on the
    grounds that converting needs the molecular form and the measurement record does not
    establish one.

    That was right about the wrong number and wrong about the molecular form: the measurement
    does not carry it, but the CANDIDATE does, and this repository computes it for every
    candidate it evaluates. With `free_base_mass_da` passed, the refusal becomes a conversion.
    It matters because the refusal was not a rare branch -- across every measurement ever
    submitted to this deployment, 17 readings arrive beside a prediction and all 17 are
    refused, 14 of them for the unit alone.

    Censoring is handled rather than dropped. A ">" reading cannot give a ratio, but it does
    give a FLOOR: the true value is at least that far from the prediction, and in the direction
    the bound points. Six of those 17 rows are bounds.
    """
    from amp.bench.translation_risk import ug_per_ml_to_micromolar

    annotated = []
    for row in measurements:
        row = dict(row)
        predicted = matched_predicted_value(row.get("endpoint"), trained_predictions)
        if predicted is not None:
            row["predicted_value"] = predicted
            row["predicted_unit"] = "uM"
            unit = str(row.get("unit") or "")
            value = row.get("value")
            in_micromolar = bool(MICROMOLAR.match(unit))
            convertible = (bool(MASS_PER_VOLUME.match(unit)) and free_base_mass_da
                           and isinstance(value, (int, float)) and value > 0)
            if convertible:
                converted = ug_per_ml_to_micromolar(value, free_base_mass_da)
                if converted:
                    row["value_um"] = round(converted, 3)
                    row["converted_from"] = unit
                    row["conversion_mass_da"] = round(float(free_base_mass_da), 2)
                    # The honest limit on the converted number. The mass is computed for a free
                    # acid with free termini, so a declared amide or a formed disulfide shifts
                    # it by about a dalton -- under 0.1 %, far below the fold-differences this
                    # is used for. What can matter much more is on the other side of the
                    # division: a ug/mL figure computed from GROSS weight overstates the peptide
                    # by the counter-ion and the purity together, around a quarter for an
                    # acetate salt at 95 %, which is most of a two-fold difference on its own.
                    row["conversion_caveat"] = (
                        "Converted with this candidate's free-base mass, computed for a free "
                        "peptide with its recorded molecular form. If the ug/mL figure was itself computed from "
                        "gross weighed mass rather than measured net peptide content, it "
                        "overstates the peptide by roughly a quarter for an acetate salt at "
                        "95 % purity -- check the certificate of analysis before reading a "
                        "two-fold difference as biology.")
                    value, in_micromolar = converted, True
            if not in_micromolar:
                # Three different reasons, and they are not interchangeable: a mass per
                # volume is convertible in principle and this candidate's mass was simply not
                # to hand; a percentage at a stated dose is a different quantity and no mass
                # would help; an unstated unit is unknown rather than wrong.
                if MASS_PER_VOLUME.match(unit):
                    why = ("; converting needs this candidate's molecular mass, which is not "
                           "available on this record, so no fold-difference is shown.")
                elif not unit:
                    why = ("; without a unit the reading cannot be placed on any scale, so no "
                           "fold-difference is shown.")
                else:
                    why = ("; that is a different quantity from a concentration, so no "
                           "fold-difference is shown no matter what the mass is.")
                row["prediction_not_comparable"] = (
                    "The prediction is in uM and this reading is in "
                    + (unit or "an unstated unit") + why)
            elif isinstance(value, (int, float)) and value > 0 and predicted > 0:
                ratio = round(max(value, predicted) / min(value, predicted), 2)
                qualifier = str(row.get("qualifier") or "=").strip()
                if qualifier == "=":
                    row["fold_difference_from_prediction"] = ratio
                elif qualifier in (">", ">="):
                    # The plate stopped here, so the true value is above this bound. The
                    # distance from the prediction is therefore a floor, not a measurement.
                    row["fold_difference_is_at_least"] = ratio
                    row["bound_direction"] = "above"
        annotated.append(row)
    return annotated


def wetlab_measurements_by_candidate(snapshot):
    """Group researcher-submitted wetlab observations (studio_store's
    `measurements` table, populated only via the reviewed CSV-import path in
    files.validate_measurements/the /import endpoint, so every row here
    already passed validation) by candidate_id, newest first.

    This is the one place real wetlab ground truth re-enters computed
    evaluation: import alone only put it in raw chat context for the model to
    notice or not. Grouping it here lets evaluate_candidates attach it
    directly to the matching candidate's row, so a real measured value is
    visible next to the prediction it can now be checked against, not just a
    row in an import log the model has to remember to reread.
    """
    by_candidate: dict[str, list[dict]] = {}
    for row in snapshot.get("measurements", []):
        payload = row.get("payload") or {}
        cid = payload.get("candidate_id")
        if not cid:
            continue
        by_candidate.setdefault(cid, []).append({
            "endpoint": payload.get("endpoint"), "qualifier": payload.get("qualifier", "="),
            "value": payload.get("value"), "unit": payload.get("unit"), "condition": payload.get("condition"),
            "evidence_type": "user_reported_measurement", "recorded_at": row.get("created"),
            "source_attachment_id": row.get("attachment_id"),
        })
    for rows in by_candidate.values():
        rows.sort(key=lambda r: r.get("recorded_at") or "", reverse=True)
    return by_candidate


def measurements_into_display(data, measurements):
    """Observations imported after the evaluation ran, put beside their candidate.

    evaluate_candidates attaches wetlab readings while it runs, and its docstring calls that
    the one place real ground truth re-enters a computed evaluation. Anything imported later
    never arrived: a researcher imported MIC and haemolysis for three candidates whose
    evaluation already existed, and the candidate table kept showing "-" under Measured
    while the report kept saying no measured evidence was attached -- with their own numbers
    sitting in the same research.

    Nothing stored is rewritten. The readings are merged into the display on read, matched
    to the prediction they can be checked against by the same helper the evaluation uses,
    and only where the reading is not already there.
    """
    if not measurements:
        return data
    by_candidate=wetlab_measurements_by_candidate({"measurements":measurements})
    if not by_candidate:
        return data
    predictions={candidate.get("candidate_id"):candidate.get("predictions") or []
                 for candidate in data.get("candidates",[])}
    for row in data.get("summary",[]):
        readings=by_candidate.get(row.get("candidate_id"))
        if not readings:
            continue
        existing=row.get("measured") or []
        seen={(str(r.get("endpoint")),r.get("value"),str(r.get("unit")),str(r.get("condition"))) for r in existing}
        added=[r for r in annotate_measurements_with_predictions(readings,predictions.get(row.get("candidate_id"),[]),
                                                                 free_base_mass_da(summary_row=row))
               if (str(r.get("endpoint")),r.get("value"),str(r.get("unit")),str(r.get("condition"))) not in seen]
        if added:
            row["measured"]=existing+[{**r,"imported_after_this_evaluation":True} for r in added]
            row["evidence_type"]="measured_and_computed"
    return data


def normalize_evaluation_display(payload, measurements=None):
    """Correct chemistry displays without changing stored evidence or model inputs.

    Older summaries used a legacy mass feature with one extra water molecule.
    The saved elemental-formula calculation is already correct. Reuse it for
    both old and new evaluations; do not silently alter trained feature code
    or rewrite historical predictions when repairing a research display.
    """
    data=measurements_into_display(copy.deepcopy(payload),measurements)
    # The bisection ceiling, out of everything this payload shows. Biopython searches between
    # 4.05 and 12, so a peptide still charged at an end of that range returns the bound rather
    # than a pI. research.py guards what it writes today and descriptors.py filters the profile,
    # but the panel reads this payload directly -- the candidate header prints summary.pi and the
    # properties tab renders calculated_method_dependent verbatim -- so for the 142 of 2142
    # summaries saved before that guard the researcher still read "pI 12.0" on screen. The note
    # goes with it, because a blank where a number was is a question the reader cannot answer.
    for row in data.get("summary", []):
        if isinstance(row.get("pi"), (int, float)) and row["pi"] >= PI_SEARCH_CEILING:
            row["pi"]=None
            row["pi_note"]=row.get("pi_note") or (
                "still charged at pH "+str(PI_SEARCH_CEILING)+", the top of the pI search range, "
                "so the pI is above it and this evaluation did not resolve it")
    from studio.prediction_evidence import prediction_evidence, evidence_summary
    readiness=data.get("model_readiness", {})
    summaries={row.get("candidate_id"):row for row in data.get("summary",[])}
    for candidate in data.get("candidates",[]):
        summary=summaries.get(candidate.get("candidate_id"),{})
        candidate["predictions"]=[prediction_evidence(p, readiness) for p in candidate.get("predictions", [])]
        summary["model_count"]=sum(p["status"]=="computed" for p in candidate["predictions"])
        summary["qualified_model_count"]=sum(p["validation_status"]=="qualified_computational_prediction" for p in candidate["predictions"])
        dossier=candidate.get("dossier",{}).get("candidate_dossier",{})
        sections=dossier.get("metric_sections",{})
        method=sections.get("calculated_method_dependent",{})
        # The same ceiling in the dossier the properties tab renders key by key. Nulling it in
        # the summary alone would have left the researcher comparing "pI --" in the header with
        # "estimated_pI 12.0" two clicks away, which is how this was found in the first place.
        for key in ("estimated_pI", "estimated_pI_charge_scan"):
            entry=method.get(key)
            if isinstance(entry, dict) and isinstance(entry.get("value"), (int, float)) \
                    and entry["value"] >= PI_SEARCH_CEILING:
                entry["value"]=None
                entry["assumption"]=(str(entry.get("assumption") or "").strip() + " "
                                     "The search reached the top of its range, so this is a bound "
                                     "and not a resolved pI.").strip()
        local=candidate.get("local_profiles",{})
        intrinsic=local.get("deterministic_profile",{})
        length=summary.get("length") or intrinsic.get("sequence_length")
        if length:
            for name,count_name in (("hydrophobic_fraction","hydrophobic_residue_count"),("aromatic_fraction","aromatic_residue_count")):
                if count_name in intrinsic:
                    summary.setdefault(name,round(intrinsic[count_name]/length,4))
            summary.setdefault("hydrophobic_fraction_definition","Residue fraction AVILMFWYC; descriptor, not measured solubility.")
        gravy=_value(local.get("rule_computed_profile",{}),"gravy")
        if gravy is not None:
            summary.setdefault("gravy",gravy)
        formula=_value(method,"standard_linear_formula") or {}
        resolved = sections.get("chemistry_dependent", {})
        average = _value(resolved, "average_mass")
        mono = _value(resolved, "monoisotopic_mass")
        if average is None and not dossier.get("candidate_chemistry"):
            average = formula.get("neutral_average_mass")
            mono = formula.get("neutral_monoisotopic_mass")
        if average is not None and mono is not None:
            provenance="Neutral mass from the recorded molecular form; no adducts or counterions."
            legacy=method.get("estimated_molecular_weight",{})
            if legacy.get("value") is not None and abs(float(legacy["value"])-float(average))>0.1:
                candidate.setdefault("model_feature_compatibility",{
                    "legacy_mass_feature_da":legacy["value"],
                    "status":"historical_feature_only_not_analytical_mass",
                    "note":"The sequence-only descriptor mass differs from the recorded molecular-form mass. Prediction outputs and model inputs are unchanged; use the formula-based molecular-form mass for chemistry review."
                })
            corrected={**legacy,"value":average,"unit":"Da","method":provenance,
                "evidence_type":"CALCULATED_METHOD_DEPENDENT",
                "limitations":["Calculated neutral average mass, not a measured analytical result. Confirm molecular form before concentration conversion or QC."]}
            method["estimated_molecular_weight"]=corrected
            rule=candidate.get("local_profiles",{}).get("rule_computed_profile",{})
            if "estimated_molecular_weight" in rule:
                rule["estimated_molecular_weight"]={**rule["estimated_molecular_weight"],"value":average,"method":provenance}
            summary.update({"mass_da":average,"average_mass_da":average,
                "monoisotopic_mass_da":mono,"mass_method":provenance})
        summary["database_neighbor_interpretation"]="Matches in the current local index are leads to inspect, not evidence of candidate activity or global novelty."
        summary["heuristic_review_signals"]=[{k:r.get(k) for k in ("code","label","basis","evidence_type")}
            for r in sections.get("heuristic_risk_signals",[]) if isinstance(r,dict)]
        # These are already computed for every candidate (the dossier full-detail
        # view has always had them) but were never copied into the compact
        # summary row the comparison table actually renders, so a wetlab user
        # scanning candidates side by side never saw them without opening each
        # one individually. Surface the registry's own declared "core" fields
        # (registry.py, display_priority="core") here; do not recompute --
        # only read the dossier's existing values, so this can never disagree
        # with what the detail view already shows for the same candidate.
        exact=sections.get("calculated_exact",{})
        for key in ("sequence_complexity","longest_hydrophobic_stretch"):
            value=_value(exact,key)
            if value is not None:
                summary.setdefault(key,value)
        for key in ("net_charge_at_ph_7_4","charge_density_at_ph_7_4","hydrophobic_moment_alpha_proxy",
                    "aggregation_descriptor","solubility_descriptor"):
            value=_value(method,key)
            if value is not None:
                summary.setdefault(key,value)
        review=dossier.get("evaluation_summary",{}) or {}
        # Which model produced the number, and whether a paper stands behind it, travel with
        # it. Copying only label/status/display_value stripped exactly the fields that answer
        # "where is this from" -- so Macrel's AMP probability would have arrived in the
        # comparison table as an anonymous 0.95, which is the state this whole audit exists to
        # end. amp_probability_label and hemolysis_review were not in the list at all.
        _carry=("label","status","display_value","model_name","published_method","citation",
                "held_out_rank_correlation","held_out_r2","ranks_candidates","measures")
        summary["review_signals"]={key:{k:review[key][k] for k in _carry if k in review[key]}
            for key in ("amp_probability_label","hemolysis_review","gram_negative_activity",
                        "general_toxicity_review","solubility_review",
                        "manufacturability","model_agreement","ood_status","novelty")
            if isinstance(review.get(key),dict)}
        # The HC50 the screen actually ranks on, named. The comparison table used to find the
        # first prediction in the array whose value carried an hc50_uM, which is the in-house
        # baseline because it is emitted earlier -- while every ordering decision in
        # the product uses `endpoint_readings`, which picks HemoPI2 because it is the only
        # hemolysis model here that orders unseen peptides better than chance. For melittin the
        # two differ by 52-fold: 68.7 uM in the table against 1.3 uM in the ranking. One
        # quantity, two numbers, and the safe-looking one was the one on screen.
        from studio.screening import endpoint_readings
        reading=(endpoint_readings(candidate) or {}).get("hc50_um") or {}
        if reading.get("value") is not None:
            summary["predicted_hc50_um"]=reading["value"]
            summary["predicted_hc50_model"]=reading.get("model_name")
            summary["predicted_hc50_chosen_because"]=reading.get("chosen_because")
    data["interpretation_guidance"]={
        "selection":"Use measured context when available; otherwise compare descriptor diversity and specific testable liabilities. An unvalidated MIC estimate cannot establish a higher probability of success.",
        "neighbors":"Inspect the matched molecule, chemistry, strain and endpoint before using a database record as evidence. Low-identity neighbors are search leads, not activity support.",
        "heuristics":"Shorter length or fewer heuristic flags does not establish lower toxicity, better expression or easier formulation.",
        "mass":"Average and monoisotopic masses are separate neutral, free-terminus calculations. Neither is a measured product identity or purity result."
    }
    data["display_chemistry_version"]="formula_mass_v2"
    data["prediction_evidence"]=evidence_summary(data.get("candidates", []), readiness)
    return data


def why_a_model_output_is_not_evidence(output: dict) -> str | None:
    """The reason a prediction is kept out of the dossier, or None if it belongs there.

    Two different judgements used to share one clause, `not output.get("train_size")`:

      * a rule proxy is a formula with constants chosen in this repository, and
      * a local model with no recorded training set has no artifact behind its number.

    A program published by another group is neither. It has no training-set size *of ours*
    because we did not train it, and it was being excluded with the reason "Rule proxy, not a
    validated biological endpoint" -- which is false twice over. HemoPI2 escaped only because
    its card happens to record the authors' 1540 rows; Macrel, whose card deliberately records
    no figure of our own, was dropped, and the AMP probability column read "Not computed" for
    every candidate as a result.

    This is a named rule rather than an inline condition so that a test can hold it.
    """
    if "proxy" in str(output.get("model_name", "")).lower():
        return "Rule proxy, not a validated biological endpoint."
    if output.get("external_program") or output.get("external_adapter"):
        return None
    if not output.get("train_size"):
        return "Local model with no recorded training set; no artifact to stand behind the value."
    return None


def evaluate_candidates(store, thread_id, task_id, attachment_id, research_context="", candidate_ids=None, environment_ph=7.4):
    # Read once per evaluation, not per candidate: which molecule this batch specified.
    def batch_manifest():
        for item in reversed(store.snapshot(thread_id).get("research_items", [])):
            if item["kind"] != "generation":
                continue
            payload = store.item(thread_id, item["id"])["payload"] or {}
            manifest = payload.get("generation_manifest", payload)
            if manifest.get("attachment_id") == attachment_id:
                return manifest
        return {}

    generation_manifest = batch_manifest()
    batch_amide = bool(((generation_manifest.get("design_constraints") or {}).get("constraints") or {}).get("c_terminal_amide"))

    from amp.analysis.deterministic_profile import build_sequence_review_profiles
    from amp.analysis.candidate_evidence_dossier import (build_candidate_evidence_dossier,
                                                          whole_peptide_charge_at_ph)
    from Bio.SeqUtils.ProtParam import ProteinAnalysis
    from amp.analysis.ampselect_pipeline import _run_ampselect_pipeline, _json_safe
    from amp.datahub.search_service import get_amp_database_service
    from amp.tools.predictors import predict_candidate, prewarm_external_models
    from amp.tools.predictor_quality import evaluate_predictor_readiness

    attachment=store.attachment(thread_id,attachment_id)
    rows=sequence_rows(attachment["payload"])
    selected=set(candidate_ids or [])
    if selected-set(name for name,_ in rows):
        raise ValueError("Some candidate IDs are absent from the original file.")
    rows=[(name,seq) for name,seq in rows if not selected or name in selected]
    # Preserve explicit chemistry columns. Never borrow another batch's termini.
    chemistry_rows = {str(r.get("candidate_id")): r for r in attachment["payload"].get("rows", [])
                      if isinstance(r, dict) and r.get("candidate_id")}
    candidates=[]; failures=[]
    for name,seq in rows:
        if not seq or len(seq)>5000 or set(seq)-set("ACDEFGHIKLMNPQRSTVWY"):
            failures.append({"candidate_id":name,"error":"Unsupported or ambiguous residues; review the original chemistry."})
        else:
            original = chemistry_rows.get(name, {})
            chemistry = {k: original[k] for k in ("n_terminus", "n_term", "c_terminus", "c_term",
                         "modifications", "disulfide_bonds", "cyclization", "proforma", "helm")
                         if original.get(k)}
            if not chemistry.get("c_terminus") and not chemistry.get("c_term") and batch_amide:
                chemistry["c_terminus"] = "c_terminal_amide"
            candidates.append({"candidate_id":name,"sequence":seq, **chemistry})
    if not candidates:
        raise ValueError("No valid canonical sequences are available for evaluation.")
    pre_snapshot=store.snapshot(thread_id)
    measured_by_candidate=wetlab_measurements_by_candidate(pre_snapshot)
    _active(store,task_id)
    # Use the real pipeline directly. Its legacy node's made-up fallback MIC is
    # deliberately excluded: unavailable analyses must remain unavailable.
    store.emit(thread_id,task_id,"research.progress",{"text":f"Running AMP-Select on {len(candidates)} candidates"})
    pipeline={}; pipeline_error=""
    try:
        pipeline=_run_ampselect_pipeline(candidates,{"sid":uid("evaluation")})
    except Exception:
        pipeline_error="AMP-Select could not complete. Local descriptors and evidence review remain available; no fallback activity values were substituted."
    _active(store,task_id)
    readiness=evaluate_predictor_readiness()
    # External programs load their own model on start-up, so the batch goes through in
    # one subprocess call rather than one per candidate. A failure here costs nothing:
    # each candidate still asks for its own value below.
    external_receipts={}
    try:
        external_receipts=prewarm_external_models([c["sequence"] for c in candidates])
    except Exception:
        external_receipts={}
    # A program that is installed but did not run changes which endpoints can be
    # judged, so it is said out loud rather than left in a saved receipt.
    for name,receipt in external_receipts.items():
        if receipt.get("status")!="ok":
            store.emit(thread_id,task_id,"research.progress",
                       {"text":f"{receipt.get('program',name)} did not run for this batch; its endpoint falls back to the local models. {receipt.get('reason','')}"[:400]})
    _active(store,task_id)
    profiles=[]; summaries=[]
    database=get_amp_database_service()
    for index,candidate in enumerate(candidates):
        _active(store,task_id)
        cid,seq=candidate["candidate_id"],candidate["sequence"]
        store.emit(thread_id,task_id,"research.progress",{"text":f"Evaluating candidate {index+1} of {len(candidates)}: properties, models, and database neighbors"})
        deterministic=build_sequence_review_profiles(seq)
        neighbors=[]; database_error=""
        try:
            found=database.sequence_search(seq,mode="identity",identity_threshold=0.4,limit=3,include_sequence=False)
            neighbors=found.get("matches",[])
        except Exception:
            database_error="Local similarity search did not complete. Novelty is unknown."
        nearest=neighbors[0] if neighbors else {}
        novelty={"nearest_identity":nearest.get("identity_percent"),"exact_match":nearest.get("exact_match",False),
            "nearest_name":nearest.get("name"),"ampdb_nearest_internal_id":nearest.get("internal_id"),
            "scope":"current_local_index","matches":neighbors,"error":database_error}
        try:
            outputs=predict_candidate(candidate,{"application":research_context})
        except Exception:
            outputs=[]
            failures.append({"candidate_id":cid,"error":"Local prediction adapter unavailable; no values substituted."})
        trained=[]; excluded=[]
        for output in outputs:
            reason=why_a_model_output_is_not_evidence(output)
            if reason:
                excluded.append({"model_name":output.get("model_name"),"reason":reason})
            else:
                trained.append({**output,"evidence_type":"PREDICTED","validation_status":"see_model_readiness","not_measured":True})
        # Do not feed heuristic ranking scores back as activity probabilities.
        dossier=build_candidate_evidence_dossier(candidate=candidate,metrics={},novelty=novelty,evidence_rows=[],predictor={"models":trained},
            deterministic_profile=deterministic.get("deterministic_profile",{}),rule_computed_profile=deterministic.get("rule_computed_profile",{}),risk_flags=[],hard_block_flags=[],state={"target_organisms":[research_context] if research_context else []})
        sections=dossier["candidate_dossier"]["metric_sections"]
        for output in sections["model_outputs"]:
            if output.get("task") in {"solubility","aggregation"} and output.get("status")=="computed":
                output["evidence_type"]="HEURISTIC"
                output["limitations"]=["Sequence-derived descriptor only; not measured solubility or aggregation."]
        method=sections["calculated_method_dependent"]
        # The existing dossier also exposes a SIDE-CHAIN-ONLY scan. Do not label
        # its boundary minimum as a whole-peptide pI in the concise summary.
        chemistry_model=ProteinAnalysis(seq)
        chem=(dossier.get("candidate_dossier") or {}).get("candidate_chemistry") or {}
        free_n=chem.get("n_terminus")=="free_n_terminus"
        free_c=chem.get("c_terminus")=="free_c_terminus"
        charge=whole_peptide_charge_at_ph(seq,environment_ph,free_n,free_c)
        from amp.tools.sequence_utils import (FORMAL_CHARGE_RULE, c_terminus_is_an_amide,
                                              formal_charge, isoelectric_point_reading)
        from amp.analysis.candidate_evidence_dossier import terminal_isoelectric_point
        amide=c_terminus_is_an_amide(chem.get("c_terminus"))
        formal=formal_charge(seq,c_terminal_amide=amide)
        _pi=(isoelectric_point_reading(seq) if free_n and free_c else
             terminal_isoelectric_point(seq, free_n, free_c))
        resolved_mass = _value(sections.get("chemistry_dependent", {}), "average_mass")
        chemistry_assumption=("Unmodified linear peptide with free N and C termini; other chemistry requires a separate calculation."
            if free_n and free_c else
            f"Termini as recorded: N {chem.get('n_terminus') or 'unspecified'}, C {chem.get('c_terminus') or 'unspecified'}. "
            "The charge reads them; sequence-only models do not.")
        sections["calculated_method_dependent"]["whole_peptide_charge_at_selected_ph"]={"value":charge,"evidence_type":"CALCULATED_METHOD_DEPENDENT","method":"Bjellqvist pKa with recorded terminal groups","ph":environment_ph,"assumptions":[chemistry_assumption]}
        summaries.append({"candidate_id":cid,"length":len(seq),"charge":charge,"charge_ph":environment_ph,
            "formal_charge":formal,"formal_charge_rule":FORMAL_CHARGE_RULE,
            "mass_da":resolved_mass, "c_terminus":chem.get("c_terminus"), "n_terminus":chem.get("n_terminus"),
            # None rather than 12.00 when the peptide is still positive at the top of
            # Biopython's bisection range: 18.9% of the shipped catalogue lands there.
            "pi":_pi["value"],**({"pi_note":_pi["note"]} if _pi["note"] else {}),
            "gravy":round(chemistry_model.gravy(),4),
            "hydrophobic_fraction":round(sum(seq.count(aa) for aa in "AVILMFWYC")/len(seq),4),
            "hydrophobic_fraction_definition":"Residue fraction AVILMFWYC; descriptor, not measured solubility.",
            "aromatic_fraction":round(chemistry_model.aromaticity(),4),
            "charge_method":"Bjellqvist pKa with recorded terminal groups","chemistry_assumption":chemistry_assumption,
            "nearest_identity_percent":nearest.get("identity_percent"),"neighbor_count":len(neighbors),
            "model_count":len(trained),"evidence_type":"COMPUTATIONAL_REVIEW","status":"unvalidated",
            "sequence_sha256":hashlib.sha256(seq.encode()).hexdigest(),
            "measured":annotate_measurements_with_predictions(measured_by_candidate.get(cid,[]),trained,
                                                              resolved_mass)})
        profiles.append({"candidate_id":cid,"dossier":dossier,"local_profiles":deterministic,
            "neighbors":neighbors,"predictions":trained,"excluded_proxy_endpoints":excluded})
    snapshot=store.snapshot(thread_id)
    manifests=[store.item(thread_id,item["id"])["payload"] for item in snapshot["research_items"] if item["kind"]=="generation"]
    generation=next((m for m in manifests if m.get("attachment_id")==attachment_id),{})
    condition=generation.get("condition",{})
    expected_charge=condition.get("charge_bin")
    lengths=condition.get("constraints",{}).get("scenario",{})
    for row in summaries:
        checks=[]
        lo,hi=lengths.get("min_length"),lengths.get("max_length")
        if lo is not None and hi is not None:
            checks.append({"constraint":"length","status":"pass" if lo<=row["length"]<=hi else "mismatch","requested":[lo,hi]})
        if expected_charge in {"positive","high_positive","negative","neutral"}:
            direction=(row["charge"]>0 if expected_charge in {"positive","high_positive"} else row["charge"]<0 if expected_charge=="negative" else abs(row["charge"])<=0.5)
            check={"constraint":"charge direction","status":"pass" if direction else "mismatch","requested":expected_charge,"observed":row["charge"],
                   "note":"Direction check at the stated pH; not verification of the generator's training bin."}
            # A sign test passes a peptide that is cationic only in principle. One batch of three,
            # generated for a researcher who could afford to synthesise three peptides and no more,
            # contained a +1.55 candidate that was also last in that batch on predicted MIC and on
            # selectivity; it satisfied "positive" and was presented beside the other two with
            # nothing to distinguish it. A third of the budget went to it. The floor below is a
            # convention of the literature, not a threshold the researcher set, and it is reported
            # as such -- it marks the candidate, it does not reject it.
            floor=CONVENTIONAL_CATIONIC_FLOOR.get(expected_charge)
            if direction and floor is not None and row["charge"] < floor:
                check.update(status="marginal", conventional_floor=floor,
                             note=("Positive, so it satisfies the direction requested, but at "
                                   f"{row['charge']:+.2f} it is below the {floor:+.0f} that this literature "
                                   "conventionally means by a cationic antimicrobial peptide. That floor is a "
                                   "convention, not a threshold you set. Worth keeping deliberately as a "
                                   "low-charge control, or regenerating -- but worth deciding on, not "
                                   "reading as equivalent to the rest of the batch."))
            checks.append(check)
        # "low" was accepted as a condition and verified by nothing, so it meant nothing: a
        # batch asked for 低或无 Cys returned six candidates carrying cysteine, four of them
        # with a pair -- and a pair is what does not fold in the E. coli cytoplasm, which was
        # the route that batch was generated for.
        # Both directions of the condition, because it has both. none and low are ceilings and
        # were the only ones verified; high is a floor and was the one case the check skipped
        # entirely -- the map returned None for it, so a batch asked for disulfide-rich peptides
        # was verified against nothing. A researcher who had watched linear peptides disappear
        # from serum in thirty minutes asked for two disulfide pairs, and the batch that came
        # back had four candidates with no cysteine at all and none that could form a pair. The
        # comment this replaces says it already: a condition nothing verifies means nothing. It
        # was written for the two ceilings and not for the floor.
        cys_check=cysteine_constraint_check(
            str(condition.get("cys_bin") or ""),
            next(c["sequence"] for c in candidates if c["candidate_id"]==row["candidate_id"]))
        if cys_check:
            checks.append(cys_check)
        row["constraint_checks"]=checks
    payload=redact_known_sequences(_json_safe({"schema":"studio_evaluation_v1","attachment_id":attachment_id,"research_context":research_context,
        "environment_ph":environment_ph,"summary":summaries,"candidates":profiles,"failures":failures,"generation_manifest":generation,
        "ampselect":{"status":pipeline.get("status","unavailable"),"error":pipeline_error,"rows":pipeline.get("rows",[]),"batch_summary":pipeline.get("batch_summary",{}),
            "interpretation":"AMP-Select ranking and proxy endpoints are exploratory heuristics, not measured activity, toxicity, or a final shortlist."},
        "model_readiness":readiness,"external_programs":external_receipts,"evidence_gaps":["Candidate-specific antimicrobial measurements","Activity under the intended salt, matrix and exposure conditions","Candidate-specific toxicity and selectivity","Formulation retention, release, and stability"],
        "measured_evidence_note":("Real wetlab measurements are attached to "+str(sum(1 for c in candidates if measured_by_candidate.get(c["candidate_id"])))+" of "+str(len(candidates))+" candidates in this batch (see each row's 'measured' field); these come from the researcher's own reviewed CSV import, not a prediction, and take precedence over any predicted value for the same endpoint.") if any(measured_by_candidate.get(c["candidate_id"]) for c in candidates) else "No researcher-submitted wetlab measurements are on file for any candidate in this batch.",
        "selection_status":"No candidate selected or rejected automatically."}),[c["sequence"] for c in candidates])
    payload=normalize_evaluation_display(payload)
    # Comparing the saved endpoints against each other is arithmetic the model
    # was never doing, so a stated hemolysis requirement could not be checked.
    # Compute it once here and keep it with the evaluation it describes.
    from studio.screening import screening_profile, constraint_alert
    payload["screening"]=screening_profile(payload)
    # The card's own title and subtitle are written here, not by the model, so an English
    # one in a Chinese thread is always a bug. They sit at the top of the workspace, above
    # a Chinese report, and they were the first English a Chinese researcher met.
    title,summary=research_card("evaluation",is_chinese(research_context),
                                ph=environment_ph,count=len(summaries))
    saved=store.save_item(thread_id,task_id,"evaluation",title,summary,payload)
    alert=constraint_alert(payload["screening"])
    if alert:
        store.emit(thread_id,task_id,"research.progress",{"text":alert["message"][:400]})
    return {**saved,"evaluation_id":saved["id"],"summary":payload["summary"],"failures":failures,"ampselect_status":payload["ampselect"]["status"],
        "evidence_gaps":payload["evidence_gaps"],
        "selectivity_overview":{k:v for k,v in payload["screening"].items() if k in {"evaluated","with_selectivity","selectivity_distribution","model_quality","target_coverage","definition","interpretation"}},
        "constraint_alert":alert,
        "next_action":("Read any candidate's full dossier with read_research_item(candidate_id=...). "
            "All descriptors, model limitations, and database neighbors are saved; do not ask the user to paste sequences. "
            "If the researcher stated a quantitative requirement (low hemolysis, a potency ceiling, a length or charge range), "
            "call screen_candidates with that requirement as a gate BEFORE recommending anything, and report its actual pass count.")}


def _plain_matrix(matrix,preservative=None):
    """The matrix conditions the card shows, with the source of every number."""
    conditions=[{"name_en":c.name_en,"name_zh":c.name_zh,"value":c.value,
                 "value_zh":c.shown(True),"source":c.source}
                for c in matrix.conditions]
    if preservative is not None:
        # The researcher named their own preservative. Say that one, and keep the
        # generic families as the reference they came from.
        conditions.insert(0,{"name_en":"Preservative in this formulation","name_zh":"这个配方里的防腐剂",
            "value":f"{preservative.name_en} — {preservative.note_en}",
            "value_zh":f"{preservative.name_zh}——{preservative.note_zh}",
            "source":"Stated by the researcher"})
    return {"key":matrix.key,"name_en":matrix.name_en,"name_zh":matrix.name_zh,
        "notes_en":matrix.notes_en,"notes_zh":matrix.notes_zh,
        "preservative":({"name_en":preservative.name_en,"name_zh":preservative.name_zh,
                         "family":preservative.family} if preservative else None),
        "conditions":conditions}


def _saved_descriptors(store,thread_id,attachment_id,candidate_ids):
    """Per-candidate descriptor values from the evaluations already saved here.

    Returns {} when nothing has been evaluated yet, which is honest: without the
    profile there is nothing candidate-specific to say, and the review falls back
    to the matrix-level findings that apply to every peptide equally.
    """
    from studio.descriptors import batch_profiles
    wanted=set(candidate_ids or [])
    values={}
    for item in store.snapshot(thread_id)["research_items"]:
        if item["kind"]!="evaluation":
            continue
        payload=store.item(thread_id,item["id"])["payload"]
        if payload.get("attachment_id")!=attachment_id:
            continue
        for profile in batch_profiles(payload,sorted(wanted) or None):
            cid=profile.get("candidate_id")
            if not cid or (wanted and cid not in wanted):
                continue
            flat={}
            for axis in profile.get("axes") or []:
                for metric in axis.get("metrics") or []:
                    # First writer wins: axes are ordered from exact counts to
                    # model predictions, so a measured count is never overwritten
                    # by a prediction sharing its name.
                    flat.setdefault(metric["name"],metric.get("value"))
            values.setdefault(cid,flat)
    return values


def review_formulation(store,thread_id,task_id,query,application_context,desired_release="unknown",environment=None,attachment_id=None,candidate_ids=None,source_ids=None):
    from amp.formulation.search_service import FormulationSearchService
    from amp.formulation.schemas import FormulationContext
    from amp.formulation.compatibility import assess_candidate_compatibility
    from studio.tools import _source, _plain
    from studio.papers import formulation_study
    from studio.evidence_groups import group_evidence_sources
    selected_sources={s["id"]:s for s in store.snapshot(thread_id)["sources"]}
    missing=set(source_ids or [])-set(selected_sources)
    if missing:
        raise ValueError("Some selected sources are absent from this research. Retrieve the papers before including them in a formulation review.")
    linked_sources=[selected_sources[sid] for sid in dict.fromkeys(source_ids or [])]
    service=FormulationSearchService.with_seed_evidence()
    # Specific researcher terms get first access to the result budget. The
    # legacy context search starts with generic AMP terms and can fill all ten
    # slots before the actual material or question is considered.
    found_cards=list({card.evidence_id:card for card in service.search(query,limit=80)+service.search_context(query,limit=80)}.values())
    source_cards={_source(_plain(card),"formulation")["id"]:card for card in found_cards}
    found_sources=[_source(_plain(card),"formulation") for card in found_cards]
    paper_views=group_evidence_sources(found_sources,limit=10)
    included_ids={sid for paper in paper_views for sid in paper["paper_group"]["source_ids"]}
    local_sources=[s for s in found_sources if s["id"] in included_ids]
    # Heuristic compatibility receives one representative per publication, so
    # repeated library imports cannot multiply its apparent evidence support.
    cards=[source_cards[source["id"]] for source in paper_views]
    context=FormulationContext(context_id=uid("formulation"),application_context=application_context,route_or_use_context=query,
        desired_release=desired_release,environment_context=environment or ["unknown"])
    assessments=[]
    if candidate_ids and not attachment_id:
        matching=set()
        for item in store.snapshot(thread_id)["research_items"]:
            if item["kind"]=="evaluation":
                evaluation=store.item(thread_id,item["id"])["payload"]
                if set(candidate_ids).issubset({r["candidate_id"] for r in evaluation.get("summary",[])}):
                    matching.add(evaluation["attachment_id"])
        if len(matching)!=1:
            raise ValueError("Provide the original attachment_id to review these candidates; no unique matching evaluated file was found.")
        attachment_id=matching.pop()
    descriptors={}
    if attachment_id:
        rows=sequence_rows(store.attachment(thread_id,attachment_id)["payload"])
        if candidate_ids and set(candidate_ids)-{cid for cid,_ in rows}:
            raise ValueError("A candidate ID is absent from the attached file.")
        for cid,seq in rows:
            if candidate_ids and cid not in candidate_ids:
                continue
            _active(store,task_id)
            assessments.append(_plain(assess_candidate_compatibility({"candidate_id":cid,"sequence":seq},context,cards)))
        # The evaluation beside this already computed 46 metrics per candidate,
        # including the Boman proxy whose own note says high values suggest
        # serum-protein binding. The review used to recompute a crude hydrophobic
        # fraction from the raw sequence and ignore all of them.
        descriptors=_saved_descriptors(store,thread_id,attachment_id,
                                       candidate_ids or [cid for cid,_ in rows])
    # What the peptides actually meet, and what has already been tried there.
    from amp.formulation.matrices import (detect_preservative, environment_was_recognised, matrices_for,
                                                use_environment_choices)
    from amp.formulation.precedent import survey_precedent
    from amp.formulation.exposure import assess_exposure, batch_recommendation
    # The environment is a property of the researcher's project, not of how the model
    # happened to phrase its search. A tilapia feed-additive project wrote "feed
    # additive" and "fish gut" in its own first message, the model's query said neither,
    # and the review ran against saline. Their words are read alongside the query.
    researcher_words=" ".join(str(m.get("text") or "") for m in store.snapshot(thread_id)["messages"]
                              if m.get("role")=="user")[-4000:]
    review_matrices=matrices_for(application_context,query+"\n"+researcher_words)
    # Which antimicrobial is already in the bottle, from the researcher's own
    # words. Named as a constant, a benzalkonium-preserved eye drop was told
    # about PHMB.
    preservative=detect_preservative(query)
    # Which of these papers the researcher can actually open and read. The
    # indexed cards hold a title and an abstract opening; the research corpus
    # holds the same paper split into passages with their own source IDs. A
    # citation that says "read the passage" when only a title exists is worse
    # than one that admits it is metadata.
    readable={}
    for source in store.snapshot(thread_id)["sources"]:
        provenance=source.get("provenance") or (source.get("record") or {}).get("provenance") or {}
        doc_id=provenance.get("doc_id") if isinstance(provenance,dict) else None
        if doc_id and source.get("id"):
            readable.setdefault(str(doc_id).strip().lower(),source["id"])
    precedent=survey_precedent(application_context,query,review_matrices,readable=readable)
    exposure_blocks=[]
    for matrix in review_matrices:
        if not descriptors:
            break
        _active(store,task_id)
        exposures=assess_exposure(descriptors,matrix,preservative)
        exposure_blocks.append({"matrix_key":matrix.key,"matrix_name_en":matrix.name_en,"matrix_name_zh":matrix.name_zh,
            "candidates":[e.as_dict() for e in exposures],
            "recommendation":batch_recommendation(exposures,matrix)})

    # Preserve full-text reading and citation IDs from the source reader. A
    # paper may support an analogy without being a measured candidate assay.
    indexed_sources=list({s["id"]:s for s in linked_sources+local_sources}.values())
    sources=group_evidence_sources(indexed_sources)
    publication_count=sum(s["paper_group"]["publication_count"] or 0 for s in sources)
    # Keep every row available to read_source, plus the grouped view on the
    # representative. Original library records remain untouched.
    store.save_sources(thread_id,list({s["id"]:s for s in indexed_sources+sources}.values()),task_id)
    payload={"context":_plain(context),"assessments":assessments,"sources":sources,
        "linked_source_ids":[s["id"] for s in linked_sources],
        "evidence_counting":{"source_groups":len(sources),"publication_views":publication_count,"indexed_records":len(indexed_sources),"unit":"Grouped source views; indexed records are not independent papers or replications."},
        "study_comparison":[formulation_study(s,query) for s in sources],
        "comparison_guidance":{"purpose":"Suggest useful formulation ideas and the reasons to investigate them, using the actual study passages. No route is selected by this review.",
            "for_each_idea":["Published finding and citation","Potential benefit for this project","Key differences in peptide chemistry, carrier, conditions or readout","Counterevidence or missing information","Most useful new evidence that would change the recommendation"],
            "interpretation":"Keyword matches and library tags aid reading; they are not evidence of a matched formulation or a transferability score. Distinguish study findings, analogies and proposed ideas."},
        "matrices":[_plain_matrix(m,preservative) for m in review_matrices],
        # Whether any modelled environment actually matched, or saline is standing in
        # because none did. A dairy vet's intramammary request read
        # "使用环境：生理盐水 / 缓冲液（体外）"; milk is not modelled, and fat
        # partitioning and casein binding are exactly what decides that peptide.
        "environment_recognised":environment_was_recognised(application_context,query+"\n"+researcher_words),
        # Which environment this is was read out of the researcher's words, and reading
        # can be wrong -- two were wrong in one afternoon of testing. Getting it wrong is
        # cheap to fix now and expensive later, because the whole formulation and
        # experiment branch is built on it. So the card states the inference and offers
        # the correction, rather than asking a blocking question nobody wants.
        "environment_inferred":(environment_was_recognised(application_context,query+"\n"+researcher_words)
                                and str(application_context or "").strip() in {"", "unknown"}),
        "environment_choices":use_environment_choices(),
        "exposure":exposure_blocks,
        "precedent":precedent.as_dict(),
        # The first draft written from this payload turned a rank into a property
        # -- "更低的屏蔽/吸附负担" from a verdict of "lower" -- and the
        # pre-publication check refused it, correctly, three rounds running. Every
        # finding already carries the sentence to use.
        "writing_rules":{
            "use_statement_field":"Each exposure finding carries statement_en/statement_zh: a sentence stating it with its qualification attached. Write from that sentence rather than composing one from the verdict.",
            "never":["turning a rank into a property ('lower masking burden', 'more stable', 'gentler') -- the rank is a position among these candidates, not a measured quantity",
                     "a superlative about a route or chemistry ('best', 'most suitable', 'easiest') from named-substrate examples",
                     "'all precedents are X' from the closest few; say what the retrieved set mostly shows and how many"],
            "precedent_counts":"same_environment and related_technique are counts of indexed papers, not of successes. reporting_activity_after_formulation counts a sparse tag; do not present the remainder as having failed or as untested.",
            "matrix_level":"A finding with applies_to_all is a property of the matrix and applies to every candidate equally; never attribute it to one of them."},
        "library_records_searched":len(service.evidence_cards),"evidence_type":"HEURISTIC_CONTEXT_REVIEW",
        "limitations":["Compatibility categories are heuristics; relevance to the same peptide, material and endpoint must be checked against the source.","No recipe, concentration, release time, toxicity or shelf life has been validated by this review."],
        "required_comparisons":["Free peptide versus formulated peptide at comparable peptide exposure","Carrier or surface alone","Release or retention and peptide recovery","Activity and toxicity under the intended matrix conditions"]}
    title,summary=research_card("formulation",is_chinese(query,application_context),
        subject=" ".join(query.split()) or application_context.replace("_"," "),
        publications=publication_count,records=len(indexed_sources),reviews=len(assessments))
    if len(title)>90:title=title[:87].rsplit(" ",1)[0]+"…"
    saved=store.save_item(thread_id,task_id,"formulation",title,summary,redacted(payload))
    # The full records remain in the saved review and source reader; avoid
    # repeating them alongside the same study passages in the model context.
    compact_sources=[{k:v for k,v in source.items() if k not in {"record","excerpt"}} for source in sources]
    return formulation_result(saved,payload,compact_sources)


# Everything a finding says about its axis rather than about the candidate. Identical on
# all sixteen rows of a matrix, because it describes the environment, not the peptide.
_AXIS_FIELDS = ("axis", "title_en", "title_zh", "why_here_en", "why_here_zh",
                "what_to_do_en", "what_to_do_zh", "how_to_test_en", "how_to_test_zh",
                "reference", "basis")
# What actually varies per candidate. statement_en/zh is deliberately not here: it is one
# sentence composed from the verdict, the driver and why_here, all of which are kept, and
# it was the single largest thing in the payload.
_CANDIDATE_FIELDS = ("verdict", "driver_en", "driver_zh", "rank_in_batch", "applies_to_all")


def formulation_for_reading(payload):
    """A formulation review sized to be read, without dropping what it found.

    A live turn died on HTTP 400 carrying 970,118 characters. read_research_item bounds
    what it hands back for an evaluation -- sections, eight candidates, a readiness
    summary -- and returned every other kind whole. A formulation review of sixteen
    candidates across two matrices is 400 KB, and reading it once took the request from
    477 KB to 942 KB in a single step. The report it was being read for had already been
    saved; the turn was lost publishing it.

    The size is repetition, not content. Each finding carries the axis's own explanation
    -- 创面渗出液中蛋白约 35 mg/mL，以白蛋白为主 -- restated on every candidate in both
    languages, and then a statement_* sentence composing that with the candidate's verdict
    and driver. Across a matrix those axis fields have exactly one distinct value each. So
    the axis block is lifted out once per matrix and the rows keep what varies.

    Sources keep their identity and lose their abstracts, the same trade the search
    compactor makes: a source ID still reads back in full, so nothing here is inferred or
    lost, only not repeated into this request.
    """
    exposure = []
    for matrix in payload.get("exposure") or []:
        axes, rows = {}, []
        for candidate in matrix.get("candidates") or []:
            row = {"candidate_id": candidate.get("candidate_id")}
            if candidate.get("missing_descriptors"):
                row["missing_descriptors"] = candidate["missing_descriptors"]
            for finding in candidate.get("findings") or []:
                axis = finding.get("axis")
                axes.setdefault(axis, {k: finding[k] for k in _AXIS_FIELDS if k in finding})
                row[axis] = {k: finding[k] for k in _CANDIDATE_FIELDS
                             if k in finding and finding[k] not in (None, False)}
            rows.append(row)
        exposure.append({**{k: v for k, v in matrix.items() if k != "candidates"},
                         "axes": list(axes.values()), "batch_size": len(rows), "candidates": rows,
                         "reading_note": "Each axis is stated once for the matrix; the rows carry "
                                         "each candidate's verdict and the descriptors behind it. "
                                         "Nothing was summarised."})
    sources = [{k: s[k] for k in
                ("id", "title", "year", "doi", "pmid", "pmcid", "collection", "coverage",
                 "evidence_level", "carriers", "handles") if k in s}
               for s in payload.get("sources") or []]
    compacted = {**payload}
    if exposure:
        compacted["exposure"] = exposure
    if sources:
        compacted["sources"] = sources
        compacted["source_reading_note"] = ("Sources are listed by identity. Abstract and excerpt "
                                            "text is omitted from this request, not lost: read a "
                                            "source ID for its saved evidence before any "
                                            "source-specific claim.")
    return compacted


def lift_shared_model_cards(views, key="predictions"):
    """Say once per model what a prediction row repeats on every candidate.

    A comparison over eight candidates returned 155 KB, and two such reads in one step
    took a live request from 543 KB to 878 KB -- most of a window, on a thread that had
    already lost a turn to HTTP 400. Each of the six prediction rows per candidate carried
    twenty-five fields, and twenty-three of them had exactly one distinct value across the
    eight: the model's name, version, task, valid sequence length, target scope, its
    out-of-domain warning, its calibration status, its interpretation. Those describe the
    model. Only candidate_id and value described the candidate.

    Which fields are shared is decided from the data on each call, never from a list here:
    a batch where one candidate falls out of domain keeps out_of_domain on its own row,
    because in that batch it is not shared. Nothing is summarised or dropped -- the same
    facts are stated once each instead of eight times.
    """
    groups, order = {}, []
    for view in views:
        for row in view.get(key) or []:
            ident = (row.get("model_name"), row.get("prediction_type"), row.get("task"))
            if ident not in groups:
                groups[ident] = []
                order.append(ident)
            groups[ident].append(row)
    if not order:
        return views, []

    shared_by_model = {}
    for ident in order:
        rows = groups[ident]
        fields = {name for row in rows for name in row}
        shared = {}
        for name in fields:
            if name == "candidate_id":
                continue
            values = {json.dumps(row.get(name), ensure_ascii=False, default=str, sort_keys=True)
                      for row in rows}
            if len(values) == 1 and len(rows) > 1:
                shared[name] = rows[0].get(name)
        shared_by_model[ident] = shared

    cards, trimmed = [], []
    for ident in order:
        shared = shared_by_model[ident]
        if shared:
            cards.append(shared)
    for view in views:
        rows = []
        for row in view.get(key) or []:
            ident = (row.get("model_name"), row.get("prediction_type"), row.get("task"))
            shared = shared_by_model.get(ident, {})
            kept = {k: v for k, v in row.items() if k not in shared}
            # Whatever is left has to be readable on its own, so the row keeps the name of
            # the model card it belongs to even when that name is one of the shared fields.
            for name in ("model_name", "prediction_type"):
                if name in shared:
                    kept.setdefault(name, shared[name])
            rows.append(kept)
        trimmed.append({**view, key: rows} if key in view else view)
    return trimmed, cards


def formulation_result(saved, payload, sources):
    """What review_formulation hands the model: the view the reader gives, not the payload.

    The payload reaches the model by two routes and only one was bounded. Reading the saved
    item goes through formulation_for_reading; this return did not, so the review arrived
    here whole -- 254 KB for sixteen candidates, the same repetition, in the very turn that
    produced it. It is a named function because a return expression buried in a 140-line
    tool had no test on it, and the route that was left open is exactly the kind nothing
    was watching.
    """
    return {**saved, **formulation_for_reading(payload), "sources": sources}
