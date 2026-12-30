from __future__ import annotations

from typing import Any

import pandas as pd


def _safe_mean(series: pd.Series) -> float | None:
    if series.empty:
        return None
    value = float(series.mean())
    if pd.isna(value):
        return None
    return round(value, 4)


def _fraction(frame: pd.DataFrame, mask: pd.Series) -> float:
    if frame.empty:
        return 0.0
    return round(float(mask.mean()), 4)


def compute_portfolio_metrics(
    master_df: pd.DataFrame,
    *,
    positive_label_column: str | None = None,
    high_risk_label_column: str | None = None,
) -> dict[str, Any]:
    selected = master_df[master_df["selected_for_budget"].fillna(0).astype(int) == 1].copy()
    backups = master_df[master_df["selection_status"].astype(str) == "Backup"].copy()
    requested_budget = int(master_df["selection_budget"].dropna().iloc[0]) if "selection_budget" in master_df.columns and not master_df.empty else 0

    metrics: dict[str, Any] = {
        "requested_budget": requested_budget,
        "selected_count": int(len(selected)),
        "backup_count": int(len(backups)),
        "fill_rate": round(len(selected) / max(requested_budget, 1), 4),
        "selected_cluster_count": int(selected["cluster_id"].nunique()) if "cluster_id" in selected.columns else 0,
        "selected_cluster_fraction": round(
            selected["cluster_id"].nunique() / max(len(selected), 1), 4
        )
        if "cluster_id" in selected.columns
        else 0.0,
        "selected_mean_total_score": _safe_mean(selected.get("total_score", pd.Series(dtype=float))),
        "selected_mean_activity_score": _safe_mean(selected.get("activity_score", pd.Series(dtype=float))),
        "selected_mean_safety_score": _safe_mean(selected.get("safety_score", pd.Series(dtype=float))),
        "selected_mean_stability_score": _safe_mean(selected.get("stability_score", pd.Series(dtype=float))),
        "selected_mean_developability_score": _safe_mean(selected.get("developability_score", pd.Series(dtype=float))),
        "selected_mean_novelty_adjusted_score": _safe_mean(selected.get("novelty_adjusted_score", pd.Series(dtype=float))),
        "selected_high_risk_flag_fraction": _fraction(selected, selected.get("red_flag_codes", pd.Series(dtype=str)).fillna("").astype(str) != ""),
        "selected_human_review_fraction": _fraction(selected, selected.get("human_review_required", pd.Series(dtype=str)).fillna("").astype(str) == "Yes"),
        "selected_evidence_conflict_fraction": _fraction(selected, selected.get("evidence_conflict_count", pd.Series(dtype=float)).fillna(0).astype(float) > 0),
        "id_only_export_expected": True,
    }
    if positive_label_column and positive_label_column in selected.columns:
        metrics["selected_useful_hit_rate"] = _safe_mean(selected[positive_label_column].fillna(0).astype(float))
    if high_risk_label_column and high_risk_label_column in selected.columns:
        metrics["selected_high_risk_admission_rate"] = _safe_mean(selected[high_risk_label_column].fillna(0).astype(float))
    if "nearest_identity" in selected.columns:
        metrics["selected_mean_nearest_identity"] = _safe_mean(selected["nearest_identity"].fillna(0).astype(float))
        metrics["selected_near_duplicate_fraction"] = _fraction(selected, selected["nearest_identity"].fillna(0).astype(float) >= 0.9)
    if "recommended_bucket" in selected.columns:
        metrics["bucket_distribution"] = {
            str(key): int(value)
            for key, value in selected["recommended_bucket"].value_counts().sort_index().items()
        }
    if "evidence_grade" in selected.columns:
        metrics["evidence_grade_distribution"] = {
            str(key): int(value)
            for key, value in selected["evidence_grade"].value_counts().sort_index().items()
        }
    return metrics
