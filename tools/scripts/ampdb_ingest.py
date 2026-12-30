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
from amp.datahub.schemas import to_plain_dict


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest official/manual AMP Data Hub snapshots.")
    parser.add_argument("--source", default="local_repository", help="Source id; current default indexes repository-local snapshots.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and normalize without writing SQLite.")
    parser.add_argument("--max-records", type=int, default=None)
    parser.add_argument("--offline-fixture", default="", help="JSON fixture file to ingest instead of local snapshots.")
    args = parser.parse_args()

    service = AMPDataIngestionService()
    if args.offline_fixture:
        run = service.ingest_fixture(args.offline_fixture, source_id=args.source, dry_run=args.dry_run, max_records=args.max_records)
    else:
        run = service.ingest_local_repository(dry_run=args.dry_run, max_records=args.max_records)
    print(json.dumps(to_plain_dict(run), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
