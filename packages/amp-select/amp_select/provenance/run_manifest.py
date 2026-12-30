from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .checksums import file_sha256, hash_jsonable


def _git_sha(repo_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except Exception:
        return "unknown"


def _path_payload(path: str | Path | None) -> dict[str, Any]:
    if path is None:
        return {"path": "", "sha256": ""}
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        return {"path": str(file_path), "sha256": ""}
    return {"path": str(file_path.resolve()), "sha256": file_sha256(file_path)}


def build_run_manifest(
    *,
    input_path: str | Path,
    output_dir: str | Path,
    config: dict[str, Any],
    config_path: str | Path | None,
    reference_path: str | Path | None,
    outputs: dict[str, str | Path],
    policy_version: str = "aegis_amp_safe_mas_v1",
    command: list[str] | None = None,
) -> dict[str, Any]:
    output_payload = {
        key: _path_payload(path)
        for key, path in sorted(outputs.items())
        if Path(path).exists() and Path(path).is_file()
    }
    repo_root = Path(__file__).resolve().parents[3]
    return {
        "schema_version": "1.0",
        "run_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "project": "Aegis-AMP / AMP-Select",
        "task_scope": "existing_candidate_pool_triage_only",
        "policy_version": policy_version,
        "git_sha": _git_sha(repo_root),
        "command": command or sys.argv,
        "inputs": {
            "candidate_table": _path_payload(input_path),
            "reference_table": _path_payload(reference_path),
            "config_file": _path_payload(config_path) if config_path else {"path": "default_scoring.yaml", "sha256": ""},
        },
        "hashes": {
            "config_hash": hash_jsonable(config),
            "input_hash": _path_payload(input_path)["sha256"],
            "reference_hash": _path_payload(reference_path)["sha256"] if reference_path else "",
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
        "outputs": output_payload,
        "output_dir": str(Path(output_dir).resolve()),
        "safety": {
            "raw_sequence_allowed_in_master_audit_table": True,
            "raw_sequence_allowed_in_candidate_cards": False,
            "sequence_generation_allowed": False,
            "sequence_mutation_allowed": False,
            "sequence_optimization_allowed": False,
        },
    }


def write_run_manifest(path: str | Path, manifest: dict[str, Any]) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path
