from __future__ import annotations

from pathlib import Path
from typing import Any

from .coverage_matrix import build_formulation_coverage_matrix, compact_matrix
from .schemas import DataQualityIssue, DataQualitySeverity
from .validators import issue, read_json, validate_formulation_evidence_card


def audit_formulation_evidence(evidence_path: str | Path) -> dict[str, Any]:
    cards = read_json(evidence_path, default=[]) or []
    if not isinstance(cards, list):
        cards = []
    issues: list[DataQualityIssue] = []
    for card in cards:
        if isinstance(card, dict):
            issues.extend(validate_formulation_evidence_card(card))
            if card.get("not_protocol_recommendation") is False:
                issues.append(
                    issue(
                        "formulation",
                        DataQualitySeverity.BLOCKER,
                        "Formulation evidence explicitly permits protocol recommendation",
                        record_id=str(card.get("evidence_id") or ""),
                    )
                )
    matrix = build_formulation_coverage_matrix([card for card in cards if isinstance(card, dict)])
    if matrix.summary.get("coverage_fraction", 0.0) < 0.1:
        issues.append(
            issue(
                "formulation",
                DataQualitySeverity.WARNING,
                "Formulation coverage matrix is sparse; use for general review only",
                suggested_fix="Expand metadata-only query matrix and manual curation queue before product claims.",
            )
        )
    return {
        "schema": "ampilot_formulation_audit_v1",
        "evidence_path": str(evidence_path),
        "record_count": len(cards),
        "coverage_matrix": matrix.as_dict(),
        "compact_matrix": compact_matrix(matrix),
        "issues": [row.as_dict() for row in issues],
        "hard_failures": [row.as_dict() for row in issues if row.severity == DataQualitySeverity.BLOCKER],
        "policy": {
            "usage": "high-level formulation review only",
            "blocked": ["recipe", "SOP", "exact ratio", "exact temperature/time/concentration", "clinical recommendation"],
        },
    }
