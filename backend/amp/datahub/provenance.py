from __future__ import annotations

from typing import Any

from .normalization import stable_hash
from .schemas import SourceAttribution, utc_now_iso


def source_id_from_database(value: str) -> str:
    text = str(value or "").strip().lower()
    if "dbaasp" in text:
        return "dbaasp"
    if "dramp" in text:
        return "dramp"
    if "dbamp" in text:
        return "dbamp"
    if "camp" in text:
        return "camp"
    if "apd" in text:
        return "apd"
    if "lamp" in text:
        return "lamp"
    return text.replace(" ", "_") or "manual_import"


def attribution_from_row(row: dict[str, Any], *, source_id: str | None = None) -> SourceAttribution:
    source_database = str(row.get("source_database") or row.get("source_name") or row.get("source") or "").strip()
    sid = source_id or source_id_from_database(source_database)
    source_record_id = str(row.get("source_id") or row.get("id") or row.get("evidence_id") or "").strip()
    raw_hash = stable_hash(row, prefix="sha256:")
    return SourceAttribution(
        source_id=sid,
        source_record_id=source_record_id,
        source_url=str(row.get("source_url") or row.get("url") or "").strip(),
        source_version=str(row.get("source_version") or row.get("retrieved_at") or "local_repository_snapshot"),
        retrieved_at=str(row.get("retrieved_at") or utc_now_iso()),
        raw_record_hash=raw_hash,
        license=str(row.get("license") or "database_terms_unknown"),
        field_paths={
            "sequence": "sequence",
            "name": "name",
            "activity": "activity",
            "toxicity": "toxicity",
            "target": "target",
        },
        confidence=float(row.get("confidence") or 0.75),
    )

