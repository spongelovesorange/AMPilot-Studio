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

from amp.formulation.literature_expander import expand_formulation_database


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Expand AMP formulation evidence using official metadata/abstract APIs."
    )
    parser.add_argument("--evidence-path", default=None)
    parser.add_argument("--literature-max-results", type=int, default=30)
    parser.add_argument(
        "--literature-source",
        action="append",
        default=[],
        help="Source or alias: fast, official, broad, all, pubmed, europe_pmc, crossref, openalex, semantic_scholar, biorxiv, medrxiv.",
    )
    parser.add_argument("--literature-query-budget", type=int, default=None)
    parser.add_argument("--literature-query-offset", type=int, default=0)
    parser.add_argument("--sleep-seconds", type=float, default=0.2)
    args = parser.parse_args()
    manifest = expand_formulation_database(
        evidence_path=args.evidence_path,
        literature_max_results=args.literature_max_results,
        literature_sources=args.literature_source or None,
        literature_query_budget=args.literature_query_budget,
        literature_query_offset=args.literature_query_offset,
        sleep_seconds=args.sleep_seconds,
    )
    print(
        json.dumps(
            {
                "schema": "ampilot_formulation_expansion_summary_v1",
                "evidence_path": manifest.get("evidence_path"),
                "record_count": manifest.get("record_count"),
                "pre_existing_record_count": manifest.get("pre_existing_record_count"),
                "new_or_merged_record_count": manifest.get("new_or_merged_record_count"),
                "paper_count": manifest.get("paper_count"),
                "query_count": manifest.get("query_count"),
                "query_offset": manifest.get("query_offset"),
                "sources": manifest.get("sources", []),
                "coverage_summary": manifest.get("coverage_summary", {}),
                "error_count": len(manifest.get("errors", []) or []),
                "manifest_path": str(Path(manifest.get("evidence_path", "")).parent / "formulation_expansion_manifest.json")
                if manifest.get("evidence_path")
                else "",
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
