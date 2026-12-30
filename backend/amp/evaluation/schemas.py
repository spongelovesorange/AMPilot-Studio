from __future__ import annotations

from enum import Enum
from typing import Any


class EvidenceType(str, Enum):
    CALCULATED_EXACT = "CALCULATED_EXACT"
    CALCULATED_METHOD_DEPENDENT = "CALCULATED_METHOD_DEPENDENT"
    HEURISTIC = "HEURISTIC"
    PREDICTED = "PREDICTED"
    DATABASE_REPORTED = "DATABASE_REPORTED"
    MEASURED = "MEASURED"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


EVIDENCE_TYPE_LEGEND: dict[str, str] = {
    EvidenceType.CALCULATED_EXACT.value: "Deterministic value from the locked candidate record.",
    EvidenceType.CALCULATED_METHOD_DEPENDENT.value: "Calculated descriptor with stated method, conditions, and assumptions.",
    EvidenceType.HEURISTIC.value: "Rule or threshold review signal; not a measured property.",
    EvidenceType.PREDICTED.value: "Configured model output with applicability and uncertainty metadata.",
    EvidenceType.DATABASE_REPORTED.value: "Reported source or local-index context; not a measurement of the new candidate.",
    EvidenceType.MEASURED.value: "Measured result for the same candidate and context, if explicitly attached.",
    EvidenceType.UNKNOWN.value: "Not known, not computed, insufficient evidence, or not yet configured in this run.",
    EvidenceType.NOT_APPLICABLE.value: "The method or model does not apply to this chemistry or task.",
}

ALLOWED_EVIDENCE_TYPES = frozenset(EVIDENCE_TYPE_LEGEND)

_LEGACY_EVIDENCE_MAP = {
    "NOT_COMPUTED": EvidenceType.UNKNOWN.value,
    "INSUFFICIENT_EVIDENCE": EvidenceType.UNKNOWN.value,
    "HEURISTIC_STRUCTURE_PROPENSITY": EvidenceType.HEURISTIC.value,
    "RULE_BASED_CLEAVAGE_MAP": EvidenceType.HEURISTIC.value,
    "NEAREST_NEIGHBOR_EVIDENCE": EvidenceType.DATABASE_REPORTED.value,
    "LLM_INFERRED": EvidenceType.HEURISTIC.value,
    "MODEL_NOT_AVAILABLE": EvidenceType.UNKNOWN.value,
    "CHEMISTRY_UNSUPPORTED": EvidenceType.NOT_APPLICABLE.value,
}


def normalize_evidence_type(value: Any) -> str:
    text = str(value or "").strip().upper()
    if not text:
        return EvidenceType.UNKNOWN.value
    if text in ALLOWED_EVIDENCE_TYPES:
        return text
    return _LEGACY_EVIDENCE_MAP.get(text, EvidenceType.UNKNOWN.value)


def normalize_evidence_payload(value: Any) -> Any:
    """Recursively force evidence_type fields into the public eight-label set."""
    if isinstance(value, list):
        return [normalize_evidence_payload(item) for item in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, child in value.items():
            if key == "evidence_type":
                out[key] = normalize_evidence_type(child)
                if str(child or "").strip().upper() not in ALLOWED_EVIDENCE_TYPES:
                    out.setdefault("evidence_status_detail", str(child or "").strip() or "unknown")
            else:
                out[key] = normalize_evidence_payload(child)
        return out
    return value
