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

from amp.ingestion.data_preparation import prepare_all_data, prepare_amp_database, summarize_manifest
from runtime.project_paths import runtime_root


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare AMPilot AMP DB, knowledge metadata, and formulation evidence stores.")
    parser.add_argument("--online-literature", action="store_true", help="Use approved literature metadata APIs for this run.")
    parser.add_argument("--literature-max-results", type=int, default=5)
    parser.add_argument(
        "--literature-source",
        action="append",
        default=[],
        help="Source or alias: fast, all, official, pubmed, europe_pmc, crossref, semantic_scholar, openalex, biorxiv, medrxiv. Can repeat.",
    )
    parser.add_argument(
        "--literature-query-budget",
        type=int,
        default=None,
        help="Limit AMP and formulation query matrix size. Omit or pass 0 to run the full matrix.",
    )
    parser.add_argument("--max-amp-records", type=int, default=None)
    parser.add_argument("--rebuild-amp-db", action="store_true", help="Reingest local AMP sources instead of reusing an existing SQLite index.")
    args = parser.parse_args()
    # Initialization must never replace accumulated literature or formulation research.
    existing = any(path.is_file() for name in ("knowledge", "formulation")
                   for path in (runtime_root() / name).rglob("*"))
    if existing:
        if args.online_literature:
            parser.error("Research libraries already exist and were left unchanged. Add papers through AMPilot or use enrich_literature_database.py.")
        amp = prepare_amp_database(max_records=args.max_amp_records, rebuild=args.rebuild_amp_db)
        print(json.dumps({"status": "existing_libraries_preserved", "amp_database": amp,
                          "message": "Existing knowledge and formulation files were left unchanged."}, indent=2))
        return
    manifest = prepare_all_data(
        online_literature=args.online_literature,
        literature_max_results=args.literature_max_results,
        literature_sources=args.literature_source or None,
        literature_query_budget=args.literature_query_budget,
        max_amp_records=args.max_amp_records,
        rebuild_amp_db=args.rebuild_amp_db,
    )
    print(json.dumps(summarize_manifest(manifest), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
