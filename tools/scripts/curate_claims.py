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

from amp.data_quality.literature_audit import audit_literature_manifest
from amp.data_quality.report_writer import default_data_paths
from amp.data_quality.validators import write_json, write_jsonl


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize literature metadata and generate conservative ClaimCards.")
    parser.add_argument("--knowledge-manifest", default=None)
    parser.add_argument("--claim-cards-out", default=None)
    parser.add_argument("--literature-records-out", default=None)
    parser.add_argument("--answerability-out", default=None)
    args = parser.parse_args()
    paths = default_data_paths()
    audit = audit_literature_manifest(args.knowledge_manifest or paths["knowledge_manifest"])
    claim_path = write_jsonl(args.claim_cards_out or paths["claim_cards"], audit.get("claim_cards", []))
    lit_path = write_jsonl(args.literature_records_out or paths["literature_records"], audit.get("literature_records", []))
    ans_path = write_json(args.answerability_out or paths["answerability_report"], audit.get("answerability", {}))
    print(
        json.dumps(
            {
                "schema": "ampilot_claim_curation_summary_v1",
                "claim_cards": len(audit.get("claim_cards", []) or []),
                "literature_records": len(audit.get("literature_records", []) or []),
                "claim_cards_path": str(claim_path),
                "literature_records_path": str(lit_path),
                "answerability_path": str(ans_path),
                "hard_failure_count": len(audit.get("hard_failures", []) or []),
                "issue_count": len(audit.get("issues", []) or []),
            },
            ensure_ascii=True,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
