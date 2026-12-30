"""Rebuild additional AMP sources from retained snapshots, without network I/O."""
from __future__ import annotations

import json
from pathlib import Path

from runtime.project_paths import amp_database_root
from .ingestion_service import AMPDataIngestionService
from .repository import AMPDataRepository


SAVED_SOURCES = {
    "camp": ["CAMP_R4/camp_r4_sequences.jsonl", "CAMP_R4/camp_r4_structures.jsonl"],
    "baamps": ["BaAMPs/baamps_experiments.jsonl"],
    "satpdb": ["SATPdb/satpdb_amp_subsets.jsonl"],
    "dadp": ["DADP/dadp_representative_records.jsonl"],
    "phytamp": ["PhytAMP/phytamp_records.jsonl"],
    "hemolytik2": ["Hemolytik2/hemolytik2_records.jsonl"],
    "unified_amp_2024": ["UnifiedAMP2024/unified_amp_2024_records.jsonl"],
    "peplab": ["External/peplab_records.jsonl"],
    "uniprot": ["External/uniprot_records.jsonl"],
}


def ingest_saved_sources(repository: AMPDataRepository, *, root: Path | None = None,
                         max_records: int | None = None) -> list[dict]:
    root = root or amp_database_root()
    service = AMPDataIngestionService(repository)
    remaining = max_records
    summaries = []
    for source, names in SAVED_SOURCES.items():
        if remaining is not None and remaining <= 0:
            break
        rows, missing = [], []
        for name in names:
            path = root / name
            if not path.is_file():
                missing.append(name)
                continue
            with path.open(encoding="utf-8") as stream:
                for number, line in enumerate(stream, 1):
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError as exc:
                        raise ValueError(f"Invalid saved source: {name}, line {number}") from exc
                    if not isinstance(row, dict):
                        raise ValueError(f"Expected a record in {name}, line {number}")
                    rows.append(row)
                    if remaining is not None and len(rows) >= remaining:
                        break
            if remaining is not None and len(rows) >= remaining:
                break
        run = service.ingest_rows(rows, source_id=source) if rows else None
        if remaining is not None:
            remaining -= len(rows)
        summaries.append({"source_id": source, "missing_files": missing,
                          "records_seen": len(rows), "records_imported": run.records_imported if run else 0,
                          "records_skipped": run.records_skipped if run else 0,
                          "errors": run.errors if run else []})
    return summaries
