from __future__ import annotations

from collections.abc import Iterable

from .schema import EvidenceRecord


REQUIRED_TEXT_FIELDS = (
    "evidence_id",
    "seq_id",
    "claim_type",
    "claim",
    "source_name",
    "source_url",
    "source_license",
    "retrieval_date",
    "evidence_strength",
    "supports_or_contradicts",
)
ALLOWED_CLAIM_TYPES = {
    "activity",
    "safety",
    "stability",
    "developability",
    "novelty",
    "provenance",
    "license",
    "selection",
    "risk",
}
ALLOWED_STRENGTHS = {"direct", "indirect", "weak", "conflicting"}
ALLOWED_POLARITIES = {"supports", "contradicts", "neutral"}


class EvidenceValidationError(ValueError):
    """Raised when an evidence bundle violates AMP-Select audit schema."""


def _non_empty(value: object) -> bool:
    return bool(str(value or "").strip())


def validate_evidence_record(record: EvidenceRecord | dict[str, object]) -> None:
    payload = record.to_dict() if isinstance(record, EvidenceRecord) else dict(record)
    missing = [field for field in REQUIRED_TEXT_FIELDS if not _non_empty(payload.get(field))]
    if missing:
        raise EvidenceValidationError(f"Evidence record is missing required fields: {', '.join(missing)}.")
    if payload.get("claim_type") not in ALLOWED_CLAIM_TYPES:
        raise EvidenceValidationError(f"Unsupported claim_type: {payload.get('claim_type')}.")
    if payload.get("evidence_strength") not in ALLOWED_STRENGTHS:
        raise EvidenceValidationError(f"Unsupported evidence_strength: {payload.get('evidence_strength')}.")
    if payload.get("supports_or_contradicts") not in ALLOWED_POLARITIES:
        raise EvidenceValidationError(f"Unsupported supports_or_contradicts: {payload.get('supports_or_contradicts')}.")
    if bool(payload.get("raw_sequence_exposed")):
        raise EvidenceValidationError("Evidence records must not expose raw candidate strings.")


def validate_evidence_bundle(records: Iterable[EvidenceRecord | dict[str, object]]) -> None:
    seen_ids: set[str] = set()
    for record in records:
        payload = record.to_dict() if isinstance(record, EvidenceRecord) else dict(record)
        validate_evidence_record(payload)
        evidence_id = str(payload["evidence_id"])
        if evidence_id in seen_ids:
            raise EvidenceValidationError(f"Duplicate evidence_id: {evidence_id}.")
        seen_ids.add(evidence_id)
