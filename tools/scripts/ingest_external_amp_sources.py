#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "README.md").exists() and (parent / "requirements.txt").exists():
            return parent
    return Path(__file__).resolve().parents[2]


for _path in (_repo_root() / "backend", _repo_root() / "packages" / "amp-select"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from amp.datahub.ingestion_service import AMPDataIngestionService
from amp.datahub.repository import AMPDataRepository
from amp.ingestion.ingest_external_amp_sources import external_amp_root, fetch_external_amp_rows
from amp.tools.evidence_schema import utc_now


def _run_summary(run) -> dict:
    return {
        "run_id": run.run_id,
        "source_id": run.source_id,
        "status": run.status,
        "records_seen": run.records_seen,
        "records_imported": run.records_imported,
        "records_skipped": run.records_skipped,
        "error_count": len(run.errors),
        "errors": run.errors[:20],
        "warning_count": len(run.warnings),
        "warning_types": sorted(set(run.warnings))[:20],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest external official AMP metadata sources into AMP DataHub.")
    parser.add_argument("--source", action="append", default=[], help="peplab or uniprot. Can repeat. Defaults to both.")
    parser.add_argument("--max-records-per-source", type=int, default=None)
    parser.add_argument("--refresh", action="store_true", help="Refetch source downloads/API pages instead of reusing cache.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    fetched = fetch_external_amp_rows(
        sources=args.source or None,
        max_records_per_source=args.max_records_per_source,
        refresh=args.refresh,
    )
    repository = AMPDataRepository()
    ingestion = AMPDataIngestionService(repository)
    runs = {}
    for source_id, rows in fetched.get("sources", {}).items():
        runs[source_id] = _run_summary(ingestion.ingest_rows(rows, source_id=source_id, dry_run=args.dry_run))

    manifest = {
        "schema": "ampilot_external_amp_ingestion_manifest_v1",
        "created_at": utc_now(),
        "dry_run": args.dry_run,
        "sources": {
            source_id: {"fetched_rows": len(rows), "ingestion": runs.get(source_id, {})}
            for source_id, rows in fetched.get("sources", {}).items()
        },
        "errors": fetched.get("errors", []),
        "repository_status": repository.status(),
        "policy": {
            "sources": "official downloads/APIs only",
            "raw_sequences": "stored in local AMP DB; public API remains hidden-by-default",
            "claims": "database annotation context only; not validated for generated candidates",
        },
    }
    out = external_amp_root() / ("external_amp_ingestion_manifest_dry_run.json" if args.dry_run else "external_amp_ingestion_manifest.json")
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(out)
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
