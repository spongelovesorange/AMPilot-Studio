"""Heuristic formulation compatibility assessment.

This module is explicitly not a wetlab predictor. It derives high-level review
flags from peptide-level metadata and formulation context, then attaches evidence
references and uncertainty. It should never be presented as validated activity,
safety, or formulation performance.
"""
from __future__ import annotations

import math
import re
from typing import Dict, Iterable, List, Mapping, Optional

from .schemas import (
    ApplicationContext,
    CompatibilityAssessment,
    FormulationContext,
    FormulationEvidenceCard,
    RecommendationLevel,
)

HYDROPHOBIC = set("AILMFWYV")
BASIC = set("KRH")
ACIDIC = set("DE")
POLAR = set("STNQCY")


def _sequence(candidate: Mapping[str, object]) -> str:
    seq = str(candidate.get("sequence") or candidate.get("masked_sequence") or "")
    return "".join(ch for ch in seq.upper() if ch.isalpha())


def _hydrophobic_fraction(seq: str) -> float:
    if not seq:
        return math.nan
    return sum(1 for aa in seq if aa in HYDROPHOBIC) / len(seq)


def _charge_proxy(seq: str) -> int:
    return sum(1 for aa in seq if aa in BASIC) - sum(1 for aa in seq if aa in ACIDIC)


def _cys_count(seq: str) -> int:
    return seq.count("C")


def _candidate_id(candidate: Mapping[str, object]) -> str:
    return str(candidate.get("candidate_id") or candidate.get("id") or candidate.get("name") or "candidate-unknown")


def _app_context(context: FormulationContext) -> str:
    return getattr(context.application_context, "value", context.application_context)


def _formulation_type_value(card: FormulationEvidenceCard) -> str:
    return str(getattr(card.formulation_type, "value", card.formulation_type) or "unknown")


def _context_terms(context: FormulationContext) -> set[str]:
    app = _app_context(context)
    env = {str(getattr(item, "value", item) or "") for item in context.environment_context}
    text = " ".join(
        [
            app,
            str(context.route_or_use_context or ""),
            str(getattr(context.desired_release, "value", context.desired_release) or ""),
            " ".join(env),
        ]
    ).lower()
    terms = {term for term in re.split(r"[^a-z0-9_]+", text) if len(term) >= 4}
    if app == ApplicationContext.WOUND.value:
        terms.update({"wound", "dressing", "hydrogel"})
    if app == ApplicationContext.HYDROGEL.value:
        terms.update({"hydrogel", "wound"})
    if app in {ApplicationContext.SURFACE_COATING.value, ApplicationContext.MATERIAL.value, ApplicationContext.CATHETER_COATING.value}:
        terms.update({"surface", "coating", "material", "adsorption"})
    if app in {ApplicationContext.LIPOSOME.value, ApplicationContext.NANOPARTICLE.value}:
        terms.update({"liposome", "nanoparticle", "carrier", "release"})
    return terms


def _evidence_applies_to_context(card: FormulationEvidenceCard, context: FormulationContext) -> bool:
    form_type = _formulation_type_value(card)
    app = _app_context(context)
    if form_type == "unknown":
        return False
    compatible_types = {
        ApplicationContext.WOUND.value: {"hydrogel", "wound_dressing", "cream", "ointment"},
        ApplicationContext.HYDROGEL.value: {"hydrogel", "wound_dressing"},
        ApplicationContext.TOPICAL.value: {"cream", "ointment", "hydrogel", "solution"},
        ApplicationContext.SURFACE_COATING.value: {"coating", "polymer_film", "scaffold"},
        ApplicationContext.MATERIAL.value: {"coating", "polymer_film", "scaffold"},
        ApplicationContext.CATHETER_COATING.value: {"coating", "polymer_film"},
        ApplicationContext.LIPOSOME.value: {"liposome"},
        ApplicationContext.NANOPARTICLE.value: {"nanoparticle"},
    }
    if form_type in compatible_types.get(app, set()):
        return True
    terms = _context_terms(context)
    blob = " ".join([card.claim, card.limitation, card.use_in_decision, form_type]).lower()
    return any(term in blob for term in terms)


def assess_candidate_compatibility(
    candidate: Mapping[str, object],
    formulation_context: FormulationContext,
    evidence_cards: Optional[Iterable[FormulationEvidenceCard]] = None,
) -> CompatibilityAssessment:
    candidate_id = _candidate_id(candidate)
    seq = _sequence(candidate)
    hydro = _hydrophobic_fraction(seq)
    charge = _charge_proxy(seq)
    cys = _cys_count(seq)
    app_ctx = _app_context(formulation_context)
    desired_release = getattr(formulation_context.desired_release, "value", formulation_context.desired_release)
    env = {getattr(x, "value", x) for x in formulation_context.environment_context}
    relevant_cards = [card for card in (evidence_cards or []) if _evidence_applies_to_context(card, formulation_context)]
    evidence_refs = [card.evidence_id for card in relevant_cards]

    solubility_fit = "unknown"
    aggregation_risk = "unknown"
    salt_serum_protease_risk = "unknown"
    surface_adsorption_risk = "unknown"
    release_fit = "unknown"
    toxicity_context_risk = "unknown"
    uncertainty = "high"
    recommendation = RecommendationLevel.HIGH_UNCERTAINTY
    rationales: List[str] = []

    if seq:
        uncertainty = "medium"
        if charge >= 3 and (math.isnan(hydro) or hydro <= 0.55):
            solubility_fit = "reasonable_for_review"
            rationales.append("cationic charge with moderate hydrophobic fraction gives a rough solubility-review fit")
        elif not math.isnan(hydro) and hydro > 0.6:
            solubility_fit = "review_needed"
            aggregation_risk = "elevated_proxy"
            rationales.append("high hydrophobic fraction can increase aggregation or matrix-binding review needs")
        else:
            solubility_fit = "needs_review"

        if aggregation_risk == "unknown":
            aggregation_risk = "moderate_proxy" if (not math.isnan(hydro) and hydro > 0.45) else "lower_proxy"

        if "salt" in env or "serum" in env or "protease" in env:
            salt_serum_protease_risk = "context_sensitive_review_needed"
            rationales.append("salt/serum/protease context can alter apparent activity, stability, or availability")
        else:
            salt_serum_protease_risk = "not_assessed_without_context"

        if cys:
            rationales.append("Cys-containing candidates may need oxidation/disulfide or material interaction review")
    else:
        rationales.append("sequence-derived proxies unavailable; raw sequence may be gated or not generated")

    if app_ctx in {ApplicationContext.SURFACE_COATING.value, ApplicationContext.MATERIAL.value, ApplicationContext.CATHETER_COATING.value}:
        surface_adsorption_risk = "high_review_priority"
        release_fit = "surface_retention_or_release_must_be_defined"
        rationales.append("surface/material context requires adsorption, immobilization, and release interpretation review")
    elif app_ctx in {ApplicationContext.WOUND.value, ApplicationContext.HYDROGEL.value, ApplicationContext.TOPICAL.value}:
        surface_adsorption_risk = "matrix_binding_review_needed"
        release_fit = "sustained_or_local_exposure_review_needed" if desired_release in {"sustained", "unknown"} else "immediate_release_review_needed"
        toxicity_context_risk = "local_cytotoxicity_and_matrix_effect_review_needed"
        rationales.append("wound/topical/hydrogel context requires local exposure, matrix compatibility, and cytotoxicity interpretation review")
    elif app_ctx in {ApplicationContext.LIPOSOME.value, ApplicationContext.NANOPARTICLE.value}:
        surface_adsorption_risk = "carrier_interaction_review_needed"
        release_fit = "carrier_release_uncertainty"
        toxicity_context_risk = "carrier_and_peptide_toxicity_interpretation_review_needed"
        rationales.append("carrier systems can change availability and toxicity interpretation")
    else:
        surface_adsorption_risk = "unknown"
        release_fit = "unknown"
        toxicity_context_risk = "unknown"

    severe_flags = [
        solubility_fit == "review_needed",
        aggregation_risk == "elevated_proxy",
        surface_adsorption_risk in {"high_review_priority", "carrier_interaction_review_needed"},
        release_fit in {"carrier_release_uncertainty", "surface_retention_or_release_must_be_defined"},
    ]
    if all(value == "unknown" for value in [solubility_fit, aggregation_risk, surface_adsorption_risk, release_fit]):
        recommendation = RecommendationLevel.HIGH_UNCERTAINTY
    elif any(severe_flags):
        recommendation = RecommendationLevel.NEEDS_FORMULATION_REVIEW
    elif evidence_refs and uncertainty != "high":
        recommendation = RecommendationLevel.COMPATIBLE_FOR_REVIEW
    else:
        recommendation = RecommendationLevel.NEEDS_FORMULATION_REVIEW

    if not evidence_refs:
        rationales.append("no formulation evidence cards linked yet")
        if recommendation == RecommendationLevel.COMPATIBLE_FOR_REVIEW:
            recommendation = RecommendationLevel.NEEDS_FORMULATION_REVIEW

    return CompatibilityAssessment(
        candidate_id=candidate_id,
        formulation_context_id=formulation_context.context_id,
        solubility_fit=solubility_fit,
        aggregation_risk_in_context=aggregation_risk,
        salt_serum_protease_risk=salt_serum_protease_risk,
        surface_adsorption_risk=surface_adsorption_risk,
        release_fit=release_fit,
        toxicity_context_risk=toxicity_context_risk,
        evidence_refs=evidence_refs,
        uncertainty=uncertainty,
        recommendation_level=recommendation,
        rationale_summary="; ".join(rationales),
    )


def assess_candidates_for_context(
    candidates: Iterable[Mapping[str, object]],
    formulation_context: FormulationContext,
    evidence_cards: Optional[Iterable[FormulationEvidenceCard]] = None,
) -> List[CompatibilityAssessment]:
    cards = list(evidence_cards or [])
    return [assess_candidate_compatibility(candidate, formulation_context, cards) for candidate in candidates]
