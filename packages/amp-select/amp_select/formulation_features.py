"""Formulation-aware feature extensions for AMP-Select.

These features are heuristic/proxy features only. They complement, but must not
override, existing AMP-Select quantitative activity/safety/developability scores.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Mapping

HYDROPHOBIC = set("AILMFWYV")
BASIC = set("KRH")
ACIDIC = set("DE")


def sequence_proxy_features(sequence: str | None) -> Dict[str, object]:
    seq = "".join(ch for ch in (sequence or "").upper() if ch.isalpha())
    if not seq:
        return {
            "formulation_solubility_proxy": "unknown",
            "formulation_aggregation_proxy": "unknown",
            "formulation_charge_interaction_proxy": "unknown",
            "formulation_surface_adsorption_proxy": "unknown",
            "formulation_cys_modification_relevance": "unknown",
        }
    hydrophobic_fraction = sum(aa in HYDROPHOBIC for aa in seq) / len(seq)
    charge_proxy = sum(aa in BASIC for aa in seq) - sum(aa in ACIDIC for aa in seq)
    cys_count = seq.count("C")
    return {
        "formulation_hydrophobic_fraction": round(hydrophobic_fraction, 3),
        "formulation_charge_proxy": charge_proxy,
        "formulation_solubility_proxy": "reasonable_for_review" if charge_proxy >= 3 and hydrophobic_fraction <= 0.55 else "review_needed",
        "formulation_aggregation_proxy": "elevated_proxy" if hydrophobic_fraction > 0.60 else "moderate_or_lower_proxy",
        "formulation_charge_interaction_proxy": "cationic_matrix_interaction_review" if charge_proxy >= 3 else "lower_charge_proxy",
        "formulation_surface_adsorption_proxy": "hydrophobic_or_cationic_adsorption_review" if hydrophobic_fraction > 0.45 or charge_proxy >= 3 else "lower_proxy",
        "formulation_cys_modification_relevance": "review_cys_oxidation_or_linkage" if cys_count else "not_flagged",
    }


def add_formulation_features(rows: Iterable[Mapping[str, object]]) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    for row in rows:
        merged = dict(row)
        merged.update(sequence_proxy_features(str(row.get("sequence") or "")))
        merged.setdefault("formulation_delivery_context_uncertainty", "high_without_context")
        merged.setdefault("formulation_predictor_note", "not model-supervised; heuristic/evidence-based only")
        out.append(merged)
    return out


def formulation_red_flags(row: Mapping[str, object]) -> List[str]:
    flags: List[str] = []
    if row.get("formulation_aggregation_proxy") == "elevated_proxy":
        flags.append("aggregation proxy elevated; formulation review required")
    if row.get("formulation_surface_adsorption_proxy") == "hydrophobic_or_cationic_adsorption_review":
        flags.append("surface/material adsorption proxy needs review")
    if row.get("formulation_delivery_context_uncertainty") in {"high_without_context", "high"}:
        flags.append("delivery/formulation context uncertainty high")
    if row.get("formulation_cys_modification_relevance") == "review_cys_oxidation_or_linkage":
        flags.append("Cys/modification relevance should be reviewed")
    return flags


def add_formulation_red_flags(rows: Iterable[Mapping[str, object]]) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    for row in rows:
        merged = dict(row)
        existing = list(merged.get("red_flags") or [])
        merged["red_flags"] = existing + formulation_red_flags(merged)
        out.append(merged)
    return out
