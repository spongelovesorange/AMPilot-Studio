from __future__ import annotations

from pathlib import Path
from typing import Any

from runtime.project_paths import repo_root
from .model_cards import load_predictor_model_cards, model_card_diagnostics


REPO_ROOT = repo_root()
PRODUCTION_REQUIRED_TASKS = {
    "activity_or_mic": ["mic", "activity"],
    "hemolysis_or_hc50": ["hemolysis", "hc50"],
    "cytotoxicity": ["cytotoxic"],
    "stability_or_half_life": ["stability", "half-life", "half_life"],
}


def _artifact_exists(card: dict[str, Any]) -> bool:
    artifact = str(card.get("model_artifact") or "").strip()
    if not artifact:
        return False
    path = Path(artifact)
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path.exists()


def _matches_task(card: dict[str, Any], needles: list[str]) -> bool:
    text = " ".join(str(card.get(key, "") or "").lower() for key in ("model_name", "task", "label"))
    return any(needle in text for needle in needles)


def evaluate_predictor_readiness() -> dict[str, Any]:
    cards = list(load_predictor_model_cards().values())
    model_rows = []
    blockers: list[str] = []
    for card in cards:
        name = str(card.get("model_name") or "")
        metrics = card.get("metrics") if isinstance(card.get("metrics"), dict) else {}
        r2 = metrics.get("r2")
        train_size = int(card.get("train_size") or 0)
        test_size = int(card.get("test_size") or 0)
        split = str(card.get("split_strategy") or "")
        calibration = str(card.get("calibration_status") or "")
        validation = card.get("validation_provenance") or {}
        trusted_validation = (
            validation.get("label_parser") == "endpoint_bound_v2"
            and validation.get("sequence_split") == "similarity_components_v2"
            and validation.get("calibration_disjoint_from_test") is True
            and int(card.get("valid_size") or 0) >= 50
        )
        is_proxy = "proxy" in name or "proxy" in split or train_size == 0
        artifact_ok = _artifact_exists(card) if not is_proxy else False
        gate_passed = (
            not is_proxy
            and trusted_validation
            and artifact_ok
            and train_size >= 200
            and test_size >= 50
            and "cluster" in split.lower()
            and "uncalibrated" not in calibration.lower()
            and r2 is not None
            and float(r2) >= 0.2
        )
        row_blockers = []
        if not trusted_validation and not is_proxy:
            row_blockers.append("requires_independent_revalidation")
        if is_proxy:
            row_blockers.append("proxy_model")
        if not artifact_ok and not is_proxy:
            row_blockers.append("missing_artifact")
        if train_size < 200:
            row_blockers.append("small_train_set")
        if test_size < 50:
            row_blockers.append("small_test_set")
        if "cluster" not in split.lower() and not is_proxy:
            row_blockers.append("missing_cluster_split")
        if "uncalibrated" in calibration.lower():
            row_blockers.append("uncalibrated")
        if r2 is None and not is_proxy:
            row_blockers.append("missing_r2")
        elif r2 is not None and float(r2) < 0.2:
            row_blockers.append("low_r2")
        model_rows.append(
            {
                "model_name": name,
                "task": card.get("task", ""),
                "version": card.get("version", ""),
                "gate_passed": gate_passed,
                "blockers": row_blockers,
                "metrics": metrics,
                "train_size": train_size,
                "test_size": test_size,
                "split_strategy": split,
                "calibration_status": calibration,
                "artifact_available": artifact_ok,
            }
        )
        blockers.extend(f"{name}:{item}" for item in row_blockers)

    task_coverage = {}
    for task, needles in PRODUCTION_REQUIRED_TASKS.items():
        matched = [row for row in model_rows if _matches_task(row, needles)]
        task_coverage[task] = {
            "covered": bool(matched),
            "production_ready": any(row["gate_passed"] for row in matched),
            "models": [row["model_name"] for row in matched],
        }
        if not task_coverage[task]["production_ready"]:
            blockers.append(f"{task}:no_production_ready_model")
    production_ready = all(row["production_ready"] for row in task_coverage.values())
    return {
        "schema": "amp_predictor_readiness_v1",
        "registry_diagnostics": model_card_diagnostics(),
        "production_ready": production_ready,
        "task_coverage": task_coverage,
        "models": model_rows,
        "blockers": sorted(set(blockers)),
        "policy": {
            "minimum": "non-proxy artifact + train>=200 + test>=50 + cluster split + calibrated + r2>=0.2",
            "prediction_evidence_grade": "E4 until experimentally validated",
        },
    }
