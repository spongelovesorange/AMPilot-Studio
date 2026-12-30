"""Candidate evaluation platform contracts for AMPilot."""

from .schemas import (
    ALLOWED_EVIDENCE_TYPES,
    EVIDENCE_TYPE_LEGEND,
    EvidenceType,
    normalize_evidence_payload,
    normalize_evidence_type,
)

__all__ = [
    "ALLOWED_EVIDENCE_TYPES",
    "EVIDENCE_TYPE_LEGEND",
    "EvidenceType",
    "normalize_evidence_payload",
    "normalize_evidence_type",
]
