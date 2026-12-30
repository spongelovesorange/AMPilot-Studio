"""Production evidence schema and quality gates for AMP Studio."""
from __future__ import annotations

import hashlib
import re
import time
from typing import Any


GRADE_ORDER = ["E0", "E1", "E2", "E3", "E4", "E5"]
RAW_SEQUENCE_KEYS = {"sequence", "sequence_canonical", "peptide_sequence", "candidate_sequence"}
REQUIRED_EVIDENCE_FIELDS = [
    "evidence_id",
    "source_type",
    "source_name",
    "source_url",
    "license",
    "retrieved_at",
    "provenance",
    "claim",
    "evidence_grade",
]


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def evidence_grade_rank(grade: str) -> int:
    try:
        return GRADE_ORDER.index(str(grade or "E5").upper())
    except ValueError:
        return len(GRADE_ORDER) - 1


def grade_evidence(record: dict[str, Any]) -> str:
    source_type = str(record.get("source_type") or record.get("source_database") or "").lower()
    if source_type == "team_wetlab":
        return "E0"
    if record.get("same_sequence") and record.get("same_target") and record.get("experimental"):
        return "E1"
    if source_type in {"database", "apd6", "dramp", "dbaasp", "dbamp"} or record.get("source_database"):
        return "E2"
    if record.get("similar_sequence") or record.get("similar_target"):
        return "E3"
    if source_type in {"model", "proxy", "predictor"} or record.get("model_name"):
        return "E4"
    return "E5"


def stable_evidence_id(prefix: str, *parts: Any) -> str:
    payload = "|".join(str(part or "") for part in parts)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}:{digest}"


def normalize_source_url(record: dict[str, Any]) -> str:
    return str(record.get("source_url") or record.get("url") or record.get("URL") or "").strip()


def normalize_evidence_record(record: dict[str, Any], *, default_provenance: str = "") -> dict[str, Any]:
    row = dict(record or {})
    source_database = str(row.get("source_database") or "").strip()
    source_name = str(row.get("source_name") or row.get("source") or source_database or "unknown_source").strip()
    source_type = str(row.get("source_type") or ("database" if source_database else "metadata")).strip()
    row["source_type"] = source_type
    row["source_name"] = source_name
    row["source_url"] = normalize_source_url(row)
    row["url"] = row["source_url"]
    row["license"] = str(row.get("license") or "unknown").strip()
    row["retrieved_at"] = str(row.get("retrieved_at") or row.get("created_at") or utc_now()).strip()
    row["provenance"] = str(row.get("provenance") or default_provenance or f"{source_name} normalized local metadata").strip()
    row["claim"] = str(row.get("claim") or row.get("claim_text") or row.get("title") or row.get("name") or "").strip()
    row["evidence_grade"] = str(row.get("evidence_grade") or grade_evidence(row)).upper()
    if row["evidence_grade"] not in GRADE_ORDER:
        row["evidence_grade"] = "E5"
    row["evidence_id"] = str(
        row.get("evidence_id")
        or row.get("claim_id")
        or stable_evidence_id("EVIDENCE", source_name, row.get("source_id"), row.get("doi"), row.get("pmid"), row["claim"])
    )
    condition = row.get("assay_condition") or row.get("condition") or {}
    row["assay_condition"] = condition if isinstance(condition, dict) else {"raw": str(condition)}
    return row


def public_evidence_record(record: dict[str, Any], *, include_sequences: bool = False) -> dict[str, Any]:
    row = normalize_evidence_record(record)
    if include_sequences:
        return row
    return {key: value for key, value in row.items() if key not in RAW_SEQUENCE_KEYS}


def validate_evidence_record(record: dict[str, Any]) -> dict[str, Any]:
    row = normalize_evidence_record(record)
    missing = [field for field in REQUIRED_EVIDENCE_FIELDS if not str(row.get(field) or "").strip()]
    warnings: list[str] = []
    if row.get("evidence_grade") in {"E0", "E1", "E2"} and not str(row.get("citation") or row.get("pmid") or row.get("doi") or row.get("source_id") or "").strip():
        warnings.append("strong_evidence_without_identifier")
    if row.get("evidence_grade") in {"E1", "E2"} and not row.get("assay_condition"):
        warnings.append("experimental_evidence_missing_assay_condition")
    if any(key in record for key in RAW_SEQUENCE_KEYS):
        warnings.append("raw_sequence_present_internal_only")
    return {
        "schema": "amp_evidence_validation_v1",
        "valid": not missing,
        "missing_fields": missing,
        "warnings": warnings,
        "evidence_grade": row.get("evidence_grade"),
        "evidence_id": row.get("evidence_id"),
    }


def audit_evidence_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    validations = [validate_evidence_record(row) for row in records or [] if isinstance(row, dict)]
    grade_counts = {grade: 0 for grade in GRADE_ORDER}
    for row in records or []:
        if isinstance(row, dict):
            grade_counts[normalize_evidence_record(row).get("evidence_grade", "E5")] += 1
    missing_counter: dict[str, int] = {}
    warning_counter: dict[str, int] = {}
    for validation in validations:
        for field in validation.get("missing_fields", []):
            missing_counter[field] = missing_counter.get(field, 0) + 1
        for warning in validation.get("warnings", []):
            warning_counter[warning] = warning_counter.get(warning, 0) + 1
    return {
        "schema": "amp_evidence_audit_v1",
        "records": len(validations),
        "valid_records": sum(1 for row in validations if row.get("valid")),
        "invalid_records": sum(1 for row in validations if not row.get("valid")),
        "grade_counts": grade_counts,
        "missing_fields": missing_counter,
        "warnings": warning_counter,
        "quality_gate_passed": len(validations) == 0 or sum(1 for row in validations if row.get("valid")) / max(len(validations), 1) >= 0.95,
    }


def extract_target_hint(text: str) -> str:
    value = str(text or "")
    match = re.search(r"\b(?:against|vs\.?|versus)\s+([A-Z][A-Za-z_.-]+(?:\s+[a-z][A-Za-z_.-]+)?)", value)
    return match.group(1).strip() if match else ""

