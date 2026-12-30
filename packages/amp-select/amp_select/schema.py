from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd


ALLOWED_SELECTION_MODES = {"bucketed", "score_only"}
ALLOWED_SELECTION_STRATEGIES = {"strict", "conservative", "balanced", "explore", "exploratory"}
REQUIRED_INPUT_COLUMNS = {"seq_id", "sequence"}
OPTIONAL_INPUT_COLUMNS = {"generator_name", "generation_round", "parent", "target_task"}
REQUIRED_REFERENCE_COLUMNS = {"sequence"}
OPTIONAL_REFERENCE_COLUMNS = {"label", "seq_id", "source"}
REQUIRED_TOP_LEVEL_CONFIG_SECTIONS = {
    "filters",
    "reference_handling",
    "weights",
    "activity_model",
    "novelty_confidence",
    "red_flags",
    "selection",
    "clustering",
    "references",
}


class SchemaValidationError(ValueError):
    """Raised when an AMP-Select input or config schema is invalid."""


def _as_number(value: Any, path: str) -> float:
    if isinstance(value, bool):
        raise SchemaValidationError(f"{path} must be numeric, got boolean.")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(f"{path} must be numeric.") from exc


def _require_mapping(config: Any, path: str) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise SchemaValidationError(f"{path} must be a mapping.")
    return config


def _require_keys(mapping: dict[str, Any], required: set[str], path: str) -> None:
    missing = sorted(required - set(mapping))
    if missing:
        raise SchemaValidationError(f"{path} is missing required keys: {', '.join(missing)}.")


def _require_range(mapping: dict[str, Any], key: str, path: str, *, lower: float, upper: float) -> None:
    value = _as_number(mapping.get(key), f"{path}.{key}")
    if value < lower or value > upper:
        raise SchemaValidationError(f"{path}.{key} must be between {lower} and {upper}.")


def _require_positive_int(value: Any, path: str) -> None:
    if isinstance(value, bool):
        raise SchemaValidationError(f"{path} must be a positive integer.")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(f"{path} must be a positive integer.") from exc
    if parsed <= 0:
        raise SchemaValidationError(f"{path} must be a positive integer.")


def validate_config_schema(config: Any) -> dict[str, Any]:
    """Validate the scoring/selection config without changing scoring formulas."""

    cfg = _require_mapping(config, "config")
    _require_keys(cfg, REQUIRED_TOP_LEVEL_CONFIG_SECTIONS, "config")

    filters = _require_mapping(cfg["filters"], "config.filters")
    _require_keys(
        filters,
        {
            "min_length",
            "max_length",
            "allow_charge_min",
            "allow_charge_max",
            "max_identical_run",
            "max_gravy",
            "max_hydrophobic_ratio",
            "max_aggregation_proxy",
            "max_low_complexity",
        },
        "config.filters",
    )
    min_length = int(_as_number(filters["min_length"], "config.filters.min_length"))
    max_length = int(_as_number(filters["max_length"], "config.filters.max_length"))
    if min_length <= 0 or max_length < min_length:
        raise SchemaValidationError("config.filters length bounds are invalid.")
    if _as_number(filters["allow_charge_min"], "config.filters.allow_charge_min") > _as_number(
        filters["allow_charge_max"], "config.filters.allow_charge_max"
    ):
        raise SchemaValidationError("config.filters charge bounds are invalid.")
    _require_range(filters, "max_hydrophobic_ratio", "config.filters", lower=0.0, upper=1.0)
    _require_range(filters, "max_aggregation_proxy", "config.filters", lower=0.0, upper=1.0)
    _require_range(filters, "max_low_complexity", "config.filters", lower=0.0, upper=1.0)

    weights = _require_mapping(cfg["weights"], "config.weights")
    _require_keys(
        weights,
        {"activity", "safety", "stability", "developability", "novelty", "consistency_penalty"},
        "config.weights",
    )
    for key in ("activity", "safety", "stability", "developability", "novelty", "consistency_penalty"):
        value = _as_number(weights[key], f"config.weights.{key}")
        if value < 0:
            raise SchemaValidationError(f"config.weights.{key} must be non-negative.")

    activity_model = _require_mapping(cfg["activity_model"], "config.activity_model")
    blend = _require_mapping(activity_model.get("blend"), "config.activity_model.blend")
    _require_keys(blend, {"amp_likeness", "target_specific", "mic_proxy"}, "config.activity_model.blend")
    if sum(_as_number(blend[key], f"config.activity_model.blend.{key}") for key in blend) <= 0:
        raise SchemaValidationError("config.activity_model.blend must have positive total weight.")

    red_flags = _require_mapping(cfg["red_flags"], "config.red_flags")
    _require_keys(
        red_flags,
        {"hemolysis_risk", "toxicity_risk", "aggregation_risk", "protease_vulnerability", "novelty_identity"},
        "config.red_flags",
    )
    for key in red_flags:
        _require_range(red_flags, key, "config.red_flags", lower=0.0, upper=1.0)

    selection = _require_mapping(cfg["selection"], "config.selection")
    _require_keys(
        selection,
        {
            "mode",
            "strategy",
            "candidate_batch_size",
            "enable_cluster_diversity",
            "min_activity_for_selection",
            "min_safety_for_tier1",
            "min_stability_for_tier1",
            "min_total_for_tier2",
        },
        "config.selection",
    )
    mode = str(selection["mode"]).strip().lower()
    if mode not in ALLOWED_SELECTION_MODES:
        raise SchemaValidationError(
            f"config.selection.mode must be one of: {', '.join(sorted(ALLOWED_SELECTION_MODES))}."
        )
    strategy = str(selection["strategy"]).strip().lower()
    if strategy not in ALLOWED_SELECTION_STRATEGIES:
        raise SchemaValidationError(
            f"config.selection.strategy must be one of: {', '.join(sorted(ALLOWED_SELECTION_STRATEGIES))}."
        )
    _require_positive_int(selection["candidate_batch_size"], "config.selection.candidate_batch_size")
    for key in (
        "min_activity_for_selection",
        "min_safety_for_tier1",
        "min_stability_for_tier1",
        "min_total_for_tier2",
    ):
        _require_range(selection, key, "config.selection", lower=0.0, upper=1.0)

    clustering = _require_mapping(cfg["clustering"], "config.clustering")
    _require_keys(clustering, {"identity_threshold"}, "config.clustering")
    _require_range(clustering, "identity_threshold", "config.clustering", lower=0.0, upper=1.0)

    _require_mapping(cfg["reference_handling"], "config.reference_handling")
    _require_mapping(cfg["novelty_confidence"], "config.novelty_confidence")
    _require_mapping(cfg["references"], "config.references")
    return cfg


def _validate_table_columns(df: pd.DataFrame, required: set[str], allowed_optional: set[str], label: str) -> None:
    missing = sorted(required - set(df.columns))
    if missing:
        raise SchemaValidationError(f"{label} CSV is missing required columns: {', '.join(missing)}.")
    empty_columns = [column for column in required if df[column].isna().all()]
    if empty_columns:
        raise SchemaValidationError(f"{label} CSV has empty required columns: {', '.join(sorted(empty_columns))}.")
    supported = required | allowed_optional
    unsupported = sorted(set(df.columns) - supported)
    if unsupported:
        # Extra metadata columns are intentionally permitted. This function only validates hard requirements.
        return


def validate_input_table(df: pd.DataFrame, path: str | Path | None = None) -> pd.DataFrame:
    label = f"input ({path})" if path else "input"
    _validate_table_columns(df, REQUIRED_INPUT_COLUMNS, OPTIONAL_INPUT_COLUMNS, label)
    if df.empty:
        raise SchemaValidationError(f"{label} CSV must contain at least one candidate row.")
    seq_ids = df["seq_id"].fillna("").astype(str).str.strip()
    if (seq_ids == "").any():
        raise SchemaValidationError(f"{label} CSV contains blank seq_id values.")
    duplicated = sorted(seq_ids[seq_ids.duplicated()].unique())
    if duplicated:
        preview = ", ".join(duplicated[:5])
        raise SchemaValidationError(f"{label} CSV contains duplicate seq_id values: {preview}.")
    return df


def validate_reference_table(df: pd.DataFrame, path: str | Path | None = None) -> pd.DataFrame:
    label = f"reference ({path})" if path else "reference"
    _validate_table_columns(df, REQUIRED_REFERENCE_COLUMNS, OPTIONAL_REFERENCE_COLUMNS, label)
    if df.empty:
        raise SchemaValidationError(f"{label} CSV must contain at least one reference row when provided.")
    return df
