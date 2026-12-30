#!/usr/bin/env python3
"""Sync optional external AMP model source repositories.

The script fetches source code only. It does not install dependencies, import
third-party packages into AMPilot, or run any biological model inference.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from amp.tools.external_model_adapters import EXTERNAL_MODEL_REGISTRY, MODEL_SOURCE_ROOT, discover_external_model_adapters


def _run(args: list[str], cwd: Path | None = None, timeout: int = 45) -> tuple[int, str]:
    proc = subprocess.run(args, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout, check=False)
    return proc.returncode, (proc.stdout + proc.stderr)[-2000:]


def _github_slug(repo_url: str) -> str:
    parsed = urlparse(repo_url)
    path = parsed.path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return path


def _repo_metadata(row: dict) -> dict:
    repo_url = str(row.get("repo_url") or "").strip()
    target = MODEL_SOURCE_ROOT / str(row.get("default_source_dir") or row["model_id"])
    result = {
        "model_id": row["model_id"],
        "display_name": row.get("display_name", row["model_id"]),
        "repo_url": repo_url,
        "target": str(target),
        "status": "skipped",
        "default_branch": "",
        "commit": "",
        "description": "",
        "license": "",
        "message": "",
    }
    if not repo_url.startswith("https://github.com/"):
        result["message"] = "No GitHub repository URL configured."
        return result
    slug = _github_slug(repo_url)
    try:
        repo_resp = requests.get(f"https://api.github.com/repos/{slug}", timeout=20)
        if repo_resp.status_code != 200:
            result["status"] = "metadata_failed"
            result["message"] = f"GitHub metadata status {repo_resp.status_code}"
            return result
        repo_payload = repo_resp.json()
        branch = repo_payload.get("default_branch") or "main"
        commit_resp = requests.get(f"https://api.github.com/repos/{slug}/commits/{branch}", timeout=20)
        commit_payload = commit_resp.json() if commit_resp.status_code == 200 else {}
        result.update(
            {
                "status": "metadata_available",
                "default_branch": branch,
                "commit": commit_payload.get("sha", ""),
                "description": repo_payload.get("description", ""),
                "license": (repo_payload.get("license") or {}).get("spdx_id", "") or row.get("license", ""),
                "message": "GitHub metadata synced. Source clone not required for adapter discovery.",
            }
        )
    except Exception as exc:
        result["status"] = "metadata_failed"
        result["message"] = str(exc)[:500]
    return result


def _sync_repo(row: dict) -> dict:
    repo_url = str(row.get("repo_url") or "").strip()
    target = MODEL_SOURCE_ROOT / str(row.get("default_source_dir") or row["model_id"])
    result = {
        "model_id": row["model_id"],
        "display_name": row.get("display_name", row["model_id"]),
        "repo_url": repo_url,
        "target": str(target),
        "status": "skipped",
        "commit": "",
        "message": "",
    }
    if not repo_url.startswith("https://github.com/"):
        result["message"] = "No GitHub repository URL configured."
        return result
    MODEL_SOURCE_ROOT.mkdir(parents=True, exist_ok=True)
    if (target / ".git").exists():
        code, output = _run(["git", "fetch", "--depth", "1", "--filter=blob:none", "origin"], cwd=target)
        if code == 0:
            code, output = _run(["git", "reset", "--hard", "origin/HEAD"], cwd=target)
        result["status"] = "updated" if code == 0 else "update_failed"
        result["message"] = output
    elif target.exists() and any(target.iterdir()):
        result["status"] = "blocked_existing_non_git_dir"
        result["message"] = "Target exists and is not a git repository."
    else:
        if target.exists():
            target.rmdir()
        try:
            code, output = _run(["git", "clone", "--depth", "1", "--filter=blob:none", repo_url, str(target)], timeout=45)
        except subprocess.TimeoutExpired:
            code, output = 124, "Timed out while cloning source repository."
        result["status"] = "cloned" if code == 0 else "clone_failed"
        result["message"] = output
    if (target / ".git").exists():
        code, commit = _run(["git", "rev-parse", "HEAD"], cwd=target)
        if code == 0:
            result["commit"] = commit.strip().splitlines()[-1]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync external AMP model source metadata or source clones.")
    parser.add_argument("--clone", action="store_true", help="Clone repositories instead of syncing metadata only.")
    args = parser.parse_args()
    rows = [_sync_repo(row) if args.clone else _repo_metadata(row) for row in EXTERNAL_MODEL_REGISTRY]
    manifest = {
        "schema": "external_amp_model_source_sync_v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source_root": str(MODEL_SOURCE_ROOT),
        "sync_mode": "clone" if args.clone else "metadata",
        "dependency_install_performed": False,
        "model_inference_performed": False,
        "raw_sequences_processed": False,
        "rows": rows,
        "adapter_manifest_after_sync": discover_external_model_adapters(),
    }
    out_path = MODEL_SOURCE_ROOT.parent / "external_model_source_manifest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"manifest": str(out_path), "rows": rows}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
