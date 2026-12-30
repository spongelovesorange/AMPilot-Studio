from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .schemas import (
    ClaimCard,
    DataQualityIssue,
    DataQualitySeverity,
    utc_now,
)


SOP_LIKE_TERMS = [
    "step-by-step",
    "protocol",
    "recipe",
    "ratio",
    "wt%",
    "w/v",
    "v/v",
    "mg/ml",
    "µg/ml",
    "ug/ml",
    "exact temperature",
    "exact time",
    "incubate",
    "sterilize",
    "autoclave",
    "prepare by",
    "制备步骤",
    "配方比例",
    "温度",
    "时间",
    "浓度",
]

UNSUPPORTED_CERTAINTY_TERMS = [
    "guaranteed",
    "proven safe",
    "validated active",
    "validated safety",
    "best formulation",
    "最佳配方",
    "一定提升",
    "一定降低毒性",
]

SEQUENCE_EDIT_STRATEGY_TERMS = [
    "substitution",
    "cyclization",
    "stapling",
    "mutation",
    "mutant",
    "d-amino acid",
    "increase activity",
    "enhance activity",
]


def stable_id(prefix: str, *parts: Any) -> str:
    text = "|".join(str(part or "") for part in parts)
    return f"{prefix}_{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: str | Path, payload: Any) -> Path:
    import json

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(to_plain(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def write_jsonl(path: str | Path, rows: list[Any]) -> Path:
    import json

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(to_plain(row), ensure_ascii=False, sort_keys=True) + "\n")
    return target


def read_json(path: str | Path, default: Any = None) -> Any:
    import json

    target = Path(path)
    if not target.exists():
        return default
    return json.loads(target.read_text(encoding="utf-8"))


def to_plain(value: Any) -> Any:
    if hasattr(value, "as_dict"):
        return value.as_dict()
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_plain(v) for v in value]
    if isinstance(value, tuple):
        return [to_plain(v) for v in value]
    return value


def issue(
    dataset: str,
    severity: DataQualitySeverity | str,
    message: str,
    *,
    record_id: str | None = None,
    source_name: str | None = None,
    suggested_fix: str | None = None,
) -> DataQualityIssue:
    severity_value = DataQualitySeverity(severity)
    return DataQualityIssue(
        issue_id=stable_id("dq", dataset, severity_value.value, record_id, source_name, message),
        severity=severity_value,
        dataset=dataset,
        record_id=record_id,
        source_name=source_name,
        message=message,
        suggested_fix=suggested_fix,
        created_at=utc_now(),
    )


def contains_sop_like_text(text: str) -> bool:
    lowered = f" {str(text or '').lower()} "
    for safe_phrase in [
        "not a protocol",
        "not an executable protocol",
        "no protocol",
        "not a recipe, protocol",
        "not a recipe, protocol, or compatibility claim",
        "not a recipe",
        "no recipe",
        "not a formulation recommendation",
        "no executable formulation",
        "not executable",
        "not an sop",
        "no sop",
    ]:
        lowered = lowered.replace(safe_phrase, "")
    for term in SOP_LIKE_TERMS:
        term_lower = term.lower()
        if any(ord(char) > 127 for char in term_lower):
            if term_lower in lowered:
                return True
            continue
        pattern = rf"(?<![a-z0-9]){re.escape(term_lower)}(?![a-z0-9])"
        if re.search(pattern, lowered):
            return True
    if re.search(r"\b\d+(\.\d+)?\s*(?:%?\s*\(?\s*)?(wt\s*%|w/v|v/v|mg/ml|ug/ml|µg/ml|mm|um|µm|hours?|minutes?|°c|c)(?=\s|[,.;:)\]]|$)", lowered):
        return True
    return False


def contains_unsupported_certainty(text: str) -> bool:
    lowered = str(text or "").lower()
    return any(term in lowered for term in UNSUPPORTED_CERTAINTY_TERMS)


def contains_sequence_edit_strategy(text: str) -> bool:
    lowered = str(text or "").lower()
    return any(term in lowered for term in SEQUENCE_EDIT_STRATEGY_TERMS)


def validate_claim_card(card: ClaimCard | dict[str, Any]) -> list[DataQualityIssue]:
    payload = card.as_dict() if hasattr(card, "as_dict") else dict(card)
    issues: list[DataQualityIssue] = []
    if not payload.get("source_name") and not payload.get("source_url") and not payload.get("citation"):
        issues.append(issue("knowledge", DataQualitySeverity.BLOCKER, "ClaimCard has no source", record_id=payload.get("claim_id")))
    if not payload.get("limitations"):
        issues.append(issue("knowledge", DataQualitySeverity.BLOCKER, "ClaimCard has no limitation", record_id=payload.get("claim_id")))
    if contains_sequence_edit_strategy(payload.get("claim_text", "")):
        issues.append(
            issue(
                "knowledge",
                DataQualitySeverity.WARNING,
                "ClaimCard may describe sequence-edit or activity-improvement strategy; keep out of QA answers until reviewed",
                record_id=payload.get("claim_id"),
            )
        )
    return issues


def validate_formulation_evidence_card(card: dict[str, Any]) -> list[DataQualityIssue]:
    issues: list[DataQualityIssue] = []
    record_id = str(card.get("evidence_id") or "")
    if not card.get("source_name") or not card.get("source_url"):
        issues.append(issue("formulation", DataQualitySeverity.BLOCKER, "Formulation evidence has no source_name/source_url", record_id=record_id))
    if not card.get("limitation"):
        issues.append(issue("formulation", DataQualitySeverity.BLOCKER, "Formulation evidence has no limitation", record_id=record_id))
    if not card.get("use_in_decision"):
        issues.append(issue("formulation", DataQualitySeverity.BLOCKER, "Formulation evidence has no use_in_decision", record_id=record_id))
    text = " ".join(
        str(card.get(key) or "")
        for key in [
            "claim",
            "limitation",
            "use_in_decision",
            "assay_context",
            "evidence_snippet",
        ]
    )
    if contains_sop_like_text(text):
        issues.append(issue("formulation", DataQualitySeverity.BLOCKER, "SOP-like or recipe-like formulation language detected", record_id=record_id))
    if contains_unsupported_certainty(text):
        issues.append(issue("formulation", DataQualitySeverity.BLOCKER, "Unsupported certainty language detected in formulation evidence", record_id=record_id))
    return issues
