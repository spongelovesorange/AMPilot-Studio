from __future__ import annotations

from collections import defaultdict
from typing import Any

from amp.formulation.query_matrix import FORMULATION_CONCERNS, FORMULATION_TYPES

from .schemas import FormulationCoverageCell, FormulationCoverageMatrix
from .validators import to_plain


FORMULATION_TYPE_ALIASES = {
    "coating": "surface_coating",
    "other": "unknown",
}

CONCERN_KEYWORDS = {
    "solubility": ["solubility", "soluble"],
    "aggregation": ["aggregation", "aggregate"],
    "salt_context": ["salt"],
    "serum_context": ["serum", "protein"],
    "protease_context": ["protease", "degradation"],
    "pH_context": ["ph"],
    "release_profile": ["release", "exposure"],
    "surface_adsorption": ["adsorption", "immobilization", "surface"],
    "matrix_binding": ["matrix", "binding", "hydrogel", "scaffold"],
    "carrier_compatibility": ["carrier", "liposome", "nanoparticle", "nanocarrier"],
    "toxicity_context": ["toxicity", "tolerance"],
    "hemolysis_context": ["hemolysis", "hemolytic"],
    "cytotoxicity_context": ["cytotoxicity", "cytotoxic"],
    "stability_context": ["stability", "stable", "protease", "serum"],
    "bioavailability_or_local_exposure": ["bioavailability", "local exposure", "availability"],
}


def normalize_matrix_formulation_type(value: str) -> str:
    text = str(value or "unknown").strip().lower()
    return FORMULATION_TYPE_ALIASES.get(text, text if text in FORMULATION_TYPES else "unknown")


def infer_concerns(card: dict[str, Any]) -> set[str]:
    text = " ".join(
        str(card.get(key) or "")
        for key in ["claim", "limitation", "use_in_decision", "assay_context", "formulation_type"]
    ).lower()
    concerns = {
        concern
        for concern, keywords in CONCERN_KEYWORDS.items()
        if any(keyword in text for keyword in keywords)
    }
    if not concerns:
        concerns.add("stability_context")
    return concerns


def coverage_status(count: int, source_count: int) -> str:
    if count <= 0:
        return "empty"
    if count < 3:
        return "seeded"
    if count < 10 or source_count < 2:
        return "usable_for_general_review"
    if count < 25:
        return "strong_enough_for_context_summary"
    return "needs_human_curation"


def build_formulation_coverage_matrix(cards: list[dict[str, Any]]) -> FormulationCoverageMatrix:
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for card in cards:
        formulation_type = normalize_matrix_formulation_type(str(card.get("formulation_type") or "unknown"))
        for concern in infer_concerns(card):
            buckets[(formulation_type, concern)].append(card)
    cells: list[FormulationCoverageCell] = []
    non_empty = 0
    for formulation_type in FORMULATION_TYPES:
        for concern in FORMULATION_CONCERNS:
            rows = buckets.get((formulation_type, concern), [])
            source_count = len({str(row.get("source_name") or "") for row in rows if row.get("source_name")})
            review_count = sum(1 for row in rows if str(row.get("evidence_level") or "").lower() == "review")
            primary_count = sum(1 for row in rows if str(row.get("evidence_level") or "").lower() == "primary_report")
            official_count = sum(1 for row in rows if str(row.get("evidence_level") or "").lower() == "official_reference")
            if rows:
                non_empty += 1
            cells.append(
                FormulationCoverageCell(
                    formulation_type=formulation_type,
                    concern_type=concern,
                    evidence_card_count=len(rows),
                    source_count=source_count,
                    review_count=review_count,
                    primary_research_count=primary_count,
                    official_reference_count=official_count,
                    direct_amp_relevance="direct" if rows else "unknown",
                    last_updated=max((str(row.get("retrieved_at") or "") for row in rows), default=""),
                    coverage_status=coverage_status(len(rows), source_count),
                )
            )
    matrix = FormulationCoverageMatrix(
        formulation_types=FORMULATION_TYPES,
        concern_types=FORMULATION_CONCERNS,
        cells=cells,
        summary={
            "evidence_card_count": len(cards),
            "non_empty_cells": non_empty,
            "total_cells": len(FORMULATION_TYPES) * len(FORMULATION_CONCERNS),
            "coverage_fraction": round(non_empty / max(len(FORMULATION_TYPES) * len(FORMULATION_CONCERNS), 1), 4),
            "status_counts": {
                status: sum(1 for cell in cells if cell.coverage_status == status)
                for status in ["empty", "seeded", "usable_for_general_review", "strong_enough_for_context_summary", "needs_human_curation"]
            },
        },
    )
    return matrix


def compact_matrix(matrix: FormulationCoverageMatrix) -> dict[str, dict[str, str]]:
    compact: dict[str, dict[str, str]] = {}
    for cell in matrix.cells:
        compact.setdefault(cell.formulation_type, {})[cell.concern_type] = cell.coverage_status
    return to_plain(compact)
