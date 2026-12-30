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

from amp.data_quality.report_writer import run_data_audit


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit AMPilot Data Foundation assets and write readiness reports.")
    parser.add_argument("--amp-db", default=None)
    parser.add_argument("--knowledge-manifest", default=None)
    parser.add_argument("--formulation-evidence", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--data-version", default="data-foundation-v2")
    args = parser.parse_args()
    report = run_data_audit(
        amp_db=args.amp_db,
        knowledge_manifest=args.knowledge_manifest,
        formulation_evidence=args.formulation_evidence,
        out=args.out,
        data_version=args.data_version,
    )
    print(
        json.dumps(
            {
                "schema": "ampilot_data_audit_summary_v1",
                "report_path": report.get("output_paths", {}).get("data_readiness_report"),
                "readiness_score": report.get("readiness_score"),
                "release_allowed": report.get("release_allowed"),
                "amp_records": report.get("amp_records"),
                "unique_sequences": report.get("unique_sequences"),
                "literature_records": report.get("literature_records"),
                "formulation_evidence_cards": report.get("formulation_evidence_cards"),
                "hard_failure_count": len(report.get("hard_failures", []) or []),
                "warning_count": len(report.get("warnings", []) or []),
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
