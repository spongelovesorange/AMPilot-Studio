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

from amp.ingestion.ingest_part_libraries import ingest_part_libraries


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest public part-library metadata into the Aegis runtime data directory.")
    parser.add_argument("--no-igem", action="store_true", help="Skip iGEM Registry API ingestion.")
    parser.add_argument("--no-addgene", action="store_true", help="Skip Addgene public catalog metadata extraction.")
    parser.add_argument("--no-source-pages", action="store_true", help="Skip official library information pages and SEVA page extraction.")
    parser.add_argument("--igem-page-size", type=int, default=100)
    parser.add_argument("--max-igem-pages", type=int, default=None, help="Debug limit. Omit for full iGEM crawl.")
    parser.add_argument("--igem-start-page", type=int, default=1)
    parser.add_argument("--igem-end-page", type=int, default=None)
    parser.add_argument("--igem-request-delay", type=float, default=0.0)
    parser.add_argument("--append-existing", action="store_true", help="Append to existing records.jsonl/SQLite instead of replacing outputs.")
    parser.add_argument("--addgene-pages-per-query", type=int, default=4)
    parser.add_argument("--addgene-page-size", type=int, default=50)
    parser.add_argument("--addgene-query", action="append", default=[], help="Override Addgene query list. Can repeat.")
    args = parser.parse_args()

    manifest = ingest_part_libraries(
        include_igem=not args.no_igem,
        include_addgene=not args.no_addgene,
        include_source_pages=not args.no_source_pages,
        igem_page_size=args.igem_page_size,
        max_igem_pages=args.max_igem_pages,
        igem_start_page=args.igem_start_page,
        igem_end_page=args.igem_end_page,
        igem_request_delay=args.igem_request_delay,
        addgene_pages_per_query=args.addgene_pages_per_query,
        addgene_page_size=args.addgene_page_size,
        addgene_queries=args.addgene_query or None,
        append_existing=args.append_existing,
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
