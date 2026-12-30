from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any


MODEL_CARD_DIR = Path(__file__).resolve().parents[1] / "data" / "model_cards"
MODEL_CARD_PATH = MODEL_CARD_DIR / "predictor_ensemble_proxy.json"


def model_card_diagnostics() -> dict[str, Any]:
    """Expose absent/corrupt deployment assets instead of a silent empty registry."""
    files = sorted(MODEL_CARD_DIR.glob("*.json"))
    invalid = []
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            # This versioned selection-policy document lives beside model cards,
            # but has a decisions list rather than a model_name. Corrupt policy
            # JSON still fails diagnostics; it is not silently ignored by filename.
            if path.name == "organism_model_decisions.json":
                if (not isinstance(payload, dict)
                        or payload.get("schema") != "organism_model_decisions_v1"
                        or not isinstance(payload.get("decisions"), list)):
                    invalid.append(path.name)
                continue
            rows = payload.get("models", [payload]) if isinstance(payload, dict) else []
            if not isinstance(rows, list) or not rows or any(not isinstance(r, dict) or not r.get("model_name") for r in rows):
                invalid.append(path.name)
        except (ValueError, OSError):
            invalid.append(path.name)
    return {"directory_available": MODEL_CARD_DIR.is_dir(), "file_count": len(files),
            "invalid_files": invalid,
            "status": "missing" if not files else "invalid" if invalid else "loaded",
            "recovery": "Restore the deployed model cards and artifacts; do not retrain or substitute proxy endpoints to hide missing assets." if not files or invalid else ""}


@lru_cache(maxsize=1)
def load_predictor_model_cards() -> dict[str, Any]:
    cards: dict[str, Any] = {}
    for path in sorted(MODEL_CARD_DIR.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rows = payload.get("models", []) if isinstance(payload, dict) and isinstance(payload.get("models"), list) else [payload]
        for row in rows:
            if isinstance(row, dict) and row.get("model_name"):
                cards[row["model_name"]] = row
    return cards


def get_model_card(model_name: str) -> dict[str, Any]:
    return dict(load_predictor_model_cards().get(str(model_name), {}))


def model_card_summary(model_name: str) -> dict[str, Any]:
    card = get_model_card(model_name)
    return {
        "model_name": card.get("model_name", model_name),
        "version": card.get("version", ""),
        "task": card.get("task", ""),
        "training_dataset": card.get("training_dataset", ""),
        "split_strategy": card.get("split_strategy", ""),
        "metrics": card.get("metrics", {}),
        "valid_sequence_length": card.get("valid_sequence_length", []),
        "supports_modification": card.get("supports_modification", False),
        "out_of_domain_warning": card.get("out_of_domain_warning", ""),
        "calibration_status": card.get("calibration_status", ""),
        "evidence_grade": card.get("evidence_grade", "E4"),
        "limitations": card.get("limitations", []),
    }
