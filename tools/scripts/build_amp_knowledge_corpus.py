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

from amp.ingestion.build_knowledge_corpus import build_amp_knowledge_corpus


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the AMP background/literature/formulation knowledge corpus for RAG.")
    parser.add_argument("--no-web", action="store_true", help="Skip Wikipedia/Wikidata/official web pages.")
    parser.add_argument("--no-local", action="store_true", help="Skip local literature, claim cards, and formulation evidence.")
    parser.add_argument("--refresh", action="store_true", help="Refetch web sources instead of reusing cached raw responses.")
    parser.add_argument("--max-local-literature", type=int, default=None)
    parser.add_argument("--max-local-claims", type=int, default=None)
    parser.add_argument("--max-formulation", type=int, default=None)
    parser.add_argument("--wikipedia-search-limit", type=int, default=12)
    parser.add_argument("--chunk-chars", type=int, default=1400)
    args = parser.parse_args()

    manifest = build_amp_knowledge_corpus(
        include_web=not args.no_web,
        include_local=not args.no_local,
        refresh=args.refresh,
        max_local_literature=args.max_local_literature,
        max_local_claims=args.max_local_claims,
        max_formulation=args.max_formulation,
        wikipedia_search_limit=args.wikipedia_search_limit,
        chunk_chars=args.chunk_chars,
    )
    print(json.dumps(manifest, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
