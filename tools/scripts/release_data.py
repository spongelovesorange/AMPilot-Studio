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

from amp.data_quality.release_manifest import write_data_release


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze audited AMPilot data assets into a reproducible release directory.")
    parser.add_argument("--release-name", required=True)
    parser.add_argument("--amp-db", default=None)
    parser.add_argument("--knowledge-manifest", default=None)
    parser.add_argument("--formulation-evidence", default=None)
    parser.add_argument("--quality-report", default=None)
    parser.add_argument("--allow-low-readiness", action="store_true")
    args = parser.parse_args()
    result = write_data_release(
        release_name=args.release_name,
        amp_db=args.amp_db,
        knowledge_manifest=args.knowledge_manifest,
        formulation_evidence=args.formulation_evidence,
        quality_report=args.quality_report,
        allow_low_readiness=args.allow_low_readiness,
    )
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result.get("release_allowed") else 2


if __name__ == "__main__":
    raise SystemExit(main())
