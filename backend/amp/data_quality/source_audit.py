from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from amp.datahub.source_registry import source_registry

from .schemas import SourceSnapshotAudit
from .validators import stable_id


def source_registry_audit(db_path: str | Path) -> dict[str, Any]:
    db = Path(db_path)
    registry = source_registry()
    counts: dict[str, int] = {}
    unique_counts: dict[str, int] = {}
    if db.exists():
        with sqlite3.connect(db) as conn:
            conn.row_factory = sqlite3.Row
            for row in conn.execute(
                """
                SELECT source_id, COUNT(DISTINCT internal_id) AS records
                FROM source_attributions
                WHERE source_id != ''
                GROUP BY source_id
                """
            ):
                counts[str(row["source_id"])] = int(row["records"])
            for row in conn.execute(
                """
                SELECT sa.source_id, COUNT(DISTINCT ar.sequence_hash) AS unique_sequences
                FROM source_attributions sa
                JOIN amp_records ar ON ar.internal_id = sa.internal_id
                WHERE sa.source_id != '' AND ar.sequence_hash != ''
                GROUP BY sa.source_id
                """
            ):
                unique_counts[str(row["source_id"])] = int(row["unique_sequences"])
    audits: list[SourceSnapshotAudit] = []
    for source_id, source in registry.items():
        record_count = counts.get(source_id, 0)
        status = "indexed" if record_count else source.status
        warnings = []
        if not source.terms_checked:
            warnings.append("terms_not_confirmed_for_release")
        if record_count == 0 and source.enabled:
            warnings.append("source_not_present_in_current_index")
        audits.append(
            SourceSnapshotAudit(
                snapshot_id=stable_id("snapshot", source_id, record_count, status),
                source_name=source.name,
                source_type=source.source_type,
                source_url=source.base_url_or_citation,
                adapter_name=source_id,
                adapter_version="v1",
                retrieved_at=source.last_ingested_at,
                license_or_terms=source.license,
                redistribution_status="terms_apply" if source.license != "metadata_only" else "metadata_only",
                rate_limit_policy=source.rate_limit,
                raw_record_count=record_count,
                unique_record_count=unique_counts.get(source_id, 0),
                warnings=warnings,
            )
        )
    return {
        "schema": "ampilot_source_registry_audit_v1",
        "db_path": str(db),
        "sources": [row.as_dict() for row in audits],
        "counts_by_source": counts,
        "unique_sequences_by_source": unique_counts,
    }
