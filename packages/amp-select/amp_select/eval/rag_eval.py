from __future__ import annotations

import json
from pathlib import Path
from typing import Any


MISSING_LICENSE_VALUES = {"", "unknown", "not_provided", "not provided", "na", "n/a", "none"}


def _records_from_bundle(bundle: Any) -> list[dict[str, Any]]:
    if isinstance(bundle, (str, Path)):
        payload = json.loads(Path(bundle).read_text(encoding="utf-8"))
        return _records_from_bundle(payload)
    if hasattr(bundle, "to_dict"):
        return _records_from_bundle(bundle.to_dict())
    if isinstance(bundle, dict):
        records = bundle.get("records", [])
        if not isinstance(records, list):
            return []
        return [record for record in records if isinstance(record, dict)]
    if isinstance(bundle, list):
        return [record for record in bundle if isinstance(record, dict)]
    return []


def _present(value: Any) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    return bool(text) and text.lower() not in {"none", "null", "nan"}


def _has_license(record: dict[str, Any]) -> bool:
    value = str(record.get("source_license", "")).strip().lower()
    return bool(value) and value not in MISSING_LICENSE_VALUES


def evaluate_evidence_bundle(
    bundle: Any,
    *,
    expected_candidate_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Compute ID-only RAG/provenance quality metrics for an AMP-Select evidence bundle."""

    records = _records_from_bundle(bundle)
    record_count = len(records)
    candidate_ids = {str(record.get("seq_id", "")).strip() for record in records if _present(record.get("seq_id"))}
    expected_ids = {str(seq_id).strip() for seq_id in expected_candidate_ids or [] if str(seq_id).strip()}

    missing_source = [
        record
        for record in records
        if not _present(record.get("source_name"))
        or not _present(record.get("source_url"))
        or not _present(record.get("retrieval_date"))
    ]
    missing_license = [record for record in records if not _has_license(record)]
    unsupported = [
        record
        for record in records
        if not _present(record.get("claim"))
        or not _present(record.get("source_name"))
        or not _present(record.get("source_url"))
    ]
    conflicts = [
        record
        for record in records
        if str(record.get("evidence_strength", "")).strip().lower() == "conflicting"
        or str(record.get("supports_or_contradicts", "")).strip().lower() == "contradicts"
    ]
    used_by_score_without_source = [
        record
        for record in records
        if bool(record.get("used_by_score")) and (not _present(record.get("source_name")) or not _present(record.get("source_url")))
    ]
    raw_sequence_exposed = any(bool(record.get("raw_sequence_exposed")) for record in records)

    by_claim_type: dict[str, int] = {}
    by_source: dict[str, int] = {}
    for record in records:
        claim_type = str(record.get("claim_type", "unknown") or "unknown")
        source_name = str(record.get("source_name", "unknown") or "unknown")
        by_claim_type[claim_type] = by_claim_type.get(claim_type, 0) + 1
        by_source[source_name] = by_source.get(source_name, 0) + 1

    expected_coverage = 1.0
    missing_expected: list[str] = []
    if expected_ids:
        missing_expected = sorted(expected_ids - candidate_ids)
        expected_coverage = (len(expected_ids) - len(missing_expected)) / max(len(expected_ids), 1)

    return {
        "record_count": record_count,
        "candidate_count": len(candidate_ids),
        "expected_candidate_coverage": round(expected_coverage, 4),
        "missing_expected_candidate_count": len(missing_expected),
        "citation_coverage": round((record_count - len(missing_source)) / max(record_count, 1), 4),
        "license_missing_rate": round(len(missing_license) / max(record_count, 1), 4),
        "provenance_missing_rate": round(len(missing_source) / max(record_count, 1), 4),
        "unsupported_claim_rate": round(len(unsupported) / max(record_count, 1), 4),
        "evidence_conflict_rate": round(len(conflicts) / max(record_count, 1), 4),
        "source_diversity": len(by_source),
        "records_by_claim_type": dict(sorted(by_claim_type.items())),
        "records_by_source": dict(sorted(by_source.items())),
        "used_by_score_without_source_count": len(used_by_score_without_source),
        "raw_sequence_exposed": raw_sequence_exposed,
        "id_only_evidence_expected": True,
    }
