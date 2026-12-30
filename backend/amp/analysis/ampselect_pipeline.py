"""Run AMP-Select and return its actual saved outputs; failures propagate to the agent."""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

from runtime.project_paths import amp_select_root, workspace_root

AMP_SELECT_ROOT = amp_select_root()
AMP_SELECT_REFERENCE_PATH = AMP_SELECT_ROOT / "examples" / "reference_amp_library.csv"
AMP_SELECT_OUTPUT_ROOT = None  # Optional explicit override for offline benchmarks.


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except Exception:
            pass
    return str(value)


def _target_task(state: dict[str, Any]) -> str:
    condition = state.get("generation_condition", {}) or {}
    target = str(condition.get("target_context") or "broad-spectrum").replace("_", "-")
    if target in {"unknown", ""}:
        return "broad-spectrum"
    return target


def _ensure_amp_select_pipeline():
    root = str(AMP_SELECT_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    from amp_select.pipeline import run_pipeline  # type: ignore

    return run_pipeline


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _run_ampselect_pipeline(candidates: list[dict[str, Any]], state: dict[str, Any]) -> dict[str, Any]:
    run_pipeline = _ensure_amp_select_pipeline()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    output_dir = (AMP_SELECT_OUTPUT_ROOT or workspace_root() / "amp_select" / "aegis_batch") / f"{stamp}_{state.get('sid', 'session')}_{len(candidates)}candidates"
    output_dir.mkdir(parents=True, exist_ok=True)
    input_path = output_dir / "input_sequences.csv"
    with input_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["seq_id", "sequence", "generator_name", "generation_round", "parent", "target_task"])
        writer.writeheader()
        for cand in candidates:
            seq = str(cand.get("sequence") or cand.get("sequence_canonical") or "").strip().upper()
            if not seq:
                continue
            writer.writerow(
                {
                    "seq_id": cand.get("candidate_id") or cand.get("id"),
                    "sequence": seq,
                    "generator_name": cand.get("source_model") or cand.get("source") or "Aegis-AMP",
                    "generation_round": state.get("evaluation_attempts", 1) or 1,
                    "parent": cand.get("parent_template") or "",
                    "target_task": _target_task(state),
                }
            )

    outputs = run_pipeline(
        input_path=input_path,
        output_dir=output_dir,
        reference_path=AMP_SELECT_REFERENCE_PATH if AMP_SELECT_REFERENCE_PATH.exists() else None,
        selection_budget_override=min(10, max(1, len(candidates))),
        selection_strategy_override="balanced",
    )
    master_path = Path(outputs["master_table"])
    rows = _read_csv_rows(master_path)
    return {
        "status": "ok",
        "output_dir": str(output_dir),
        "files": {key: str(value) for key, value in outputs.items()},
        "rows": rows,
        "batch_summary": json.loads(Path(outputs["batch_summary"]).read_text(encoding="utf-8")) if Path(outputs["batch_summary"]).exists() else {},
    }
