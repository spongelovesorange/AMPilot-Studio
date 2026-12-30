from __future__ import annotations

import argparse
import copy
import json
import math
import shutil
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from amp_select.pipeline import load_config, run_pipeline

TIER_PRIORITY = {"Tier 1": 0, "Tier 2": 1, "Tier 3": 2, "Tier 0": 3}
ARCHETYPE_ORDER = [
    "balanced_good",
    "risky_high_activity",
    "novel_weird",
    "exact_known",
    "near_known",
    "cluster_crowding",
    "safe_but_weaker",
    "garbage",
]
OVERRIDE_PATH_ALIASES = {
    "scoring_weights.activity_score": "weights.activity",
    "scoring_weights.safety_score": "weights.safety",
    "scoring_weights.stability_score": "weights.stability",
    "scoring_weights.developability_score": "weights.developability",
    "scoring_weights.novelty_score": "weights.novelty",
    "penalties.consistency_penalty_weight": "weights.consistency_penalty",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run AMP-Select validation benchmarks.")
    parser.add_argument("--manifest", required=True, help="Path to a benchmark manifest YAML file.")
    parser.add_argument("--output", help="Override manifest report.output_dir.")
    return parser.parse_args()


def load_manifest(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def resolve_path(raw_path: str | None, repo_root: Path, manifest_dir: Path) -> Path | None:
    if raw_path is None:
        return None
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    repo_relative = repo_root / candidate
    if repo_relative.exists():
        return repo_relative
    return manifest_dir / candidate


def resolve_output_dir(raw_path: str, repo_root: Path) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return repo_root / candidate


def deep_update(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_update(merged[key], value)
        else:
            merged[key] = value
    return merged


def flatten_override_dict(overrides: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in overrides.items():
        current_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten_override_dict(value, current_key))
        else:
            flat[current_key] = value
    return flat


def normalize_override_path(path: str) -> str:
    return OVERRIDE_PATH_ALIASES.get(path, path)


def set_by_dot_path(config: dict[str, Any], path: str, value: Any) -> None:
    current = config
    parts = path.split(".")
    for part in parts[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = value


def apply_override_map(base_config: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base_config)
    for raw_path, value in flatten_override_dict(overrides).items():
        set_by_dot_path(merged, normalize_override_path(raw_path), value)
    return merged


def merge_labels(master_df: pd.DataFrame, dataset_df: pd.DataFrame) -> pd.DataFrame:
    extra_columns = [column for column in dataset_df.columns if column not in master_df.columns]
    if not extra_columns:
        return master_df
    label_df = dataset_df[["seq_id", *extra_columns]].drop_duplicates(subset=["seq_id"])
    return master_df.merge(label_df, on="seq_id", how="left")


def add_novelty_outlier_flag(master_df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
    filters = config["filters"]
    novelty_cutoff = master_df["novelty_score"].quantile(0.90)
    master_df = master_df.copy()
    master_df["novelty_outlier_flag"] = (
        (master_df["novelty_score"] >= novelty_cutoff)
        & (
            (master_df["low_complexity_score"] > filters["max_low_complexity"])
            | (master_df["hydrophobic_ratio"] > filters["max_hydrophobic_ratio"])
            | (master_df["aggregation_proxy"] > filters["max_aggregation_proxy"])
            | (master_df["developability_score"] < 0.35)
        )
    ).astype(int)
    return master_df


def split_codes(raw_value: Any) -> list[str]:
    if raw_value is None or (isinstance(raw_value, float) and math.isnan(raw_value)):
        return []
    text = str(raw_value).strip()
    if not text:
        return []
    return [item.strip() for item in text.split(";") if item.strip()]


def code_counter(series: pd.Series) -> Counter[str]:
    counts: Counter[str] = Counter()
    for value in series:
        counts.update(split_codes(value))
    return counts


def top_code_entries(counter: Counter[str], limit: int = 5) -> list[dict[str, Any]]:
    return [{"code": code, "count": int(count)} for code, count in counter.most_common(limit)]


def selection_behavior(master_df: pd.DataFrame) -> dict[str, int]:
    selected_df = master_df[master_df["recommended_bucket"] != "Not Selected"]
    return {
        "selected_for_budget_count": int(len(selected_df)),
        "tier_1_count": int((master_df["tier"] == "Tier 1").sum()),
        "recommended_synthesize_count": int((master_df["recommendation_action"] == "Recommend Round 1 Synthesis").sum()),
        "safety_first_count": int((selected_df["recommended_bucket"] == "Safety-First").sum()),
        "novelty_first_count": int((selected_df["recommended_bucket"] == "Novelty-First").sum()),
        "diversity_representative_count": int((selected_df["recommended_bucket"] == "Diversity-Representative").sum()),
    }


def reason_code_summary(master_df: pd.DataFrame, limit: int = 5) -> dict[str, list[dict[str, Any]]]:
    fast_filter_counts = code_counter(master_df.loc[master_df["pass_fast_filter"] == 0, "fast_filter_reason_codes"])
    tier_mask = master_df["tier"].isin(["Tier 1", "Tier 2"])
    decision_counts = code_counter(master_df.loc[tier_mask, "decision_reason_codes"])
    selection_counts = code_counter(master_df.loc[master_df["recommended_bucket"] != "Not Selected", "selection_reason_codes"])
    return {
        "fast_filter": top_code_entries(fast_filter_counts, limit=limit),
        "decision": top_code_entries(decision_counts, limit=limit),
        "selection": top_code_entries(selection_counts, limit=limit),
    }


def ordered_archetypes(master_df: pd.DataFrame) -> list[str]:
    if "archetype" not in master_df.columns:
        return []
    observed = [value for value in ARCHETYPE_ORDER if value in set(master_df["archetype"].dropna().astype(str))]
    remaining = sorted(set(master_df["archetype"].dropna().astype(str)) - set(observed))
    return observed + remaining


def archetype_profile(master_df: pd.DataFrame) -> dict[str, dict[str, int]]:
    if "archetype" not in master_df.columns:
        return {}
    selected_df = master_df[master_df["recommended_bucket"] != "Not Selected"]
    synth_df = master_df[master_df["recommendation_action"] == "Recommend Round 1 Synthesis"]
    profile: dict[str, dict[str, int]] = {}
    for archetype in ordered_archetypes(master_df):
        profile[archetype] = {
            "selected_count": int((selected_df["archetype"] == archetype).sum()),
            "recommend_synthesize_count": int((synth_df["archetype"] == archetype).sum()),
        }
    return profile


def archetype_budget_counts(ranked_df: pd.DataFrame, budget: int) -> dict[str, int]:
    if "archetype" not in ranked_df.columns:
        return {}
    selected_df = ranked_df.head(budget)
    counts: dict[str, int] = {}
    for archetype in ordered_archetypes(ranked_df):
        counts[archetype] = int((selected_df["archetype"] == archetype).sum())
    return counts


def budget_fill_profile(
    ranked_df: pd.DataFrame,
    master_df: pd.DataFrame,
    topk_values: list[int],
    requested_budget: int,
) -> dict[str, Any]:
    selected_total = int(ranked_df["selected_for_budget"].sum()) if "selected_for_budget" in ranked_df.columns else 0
    profile: dict[str, Any] = {
        "requested_budget": int(requested_budget),
        "selected_for_budget_count": selected_total,
        "recommended_synthesize_count": int((master_df["recommendation_action"] == "Recommend Round 1 Synthesis").sum()),
        "topk": {},
    }
    for topk in topk_values:
        topk_df = ranked_df.head(topk)
        selected_in_topk = int(topk_df["selected_for_budget"].sum()) if "selected_for_budget" in topk_df.columns else 0
        profile["topk"][str(topk)] = {
            "rank_window_n": int(len(topk_df)),
            "selected_for_budget_n": selected_in_topk,
            "spillover_not_selected_n": int(len(topk_df) - selected_in_topk),
            "recommend_synthesize_n": int((topk_df["recommendation_action"] == "Recommend Round 1 Synthesis").sum()),
        }
    return profile


def reason_code_drift(current: dict[str, list[dict[str, Any]]], reference: dict[str, list[dict[str, Any]]], limit: int = 5) -> dict[str, list[dict[str, Any]]]:
    drift: dict[str, list[dict[str, Any]]] = {}
    for section in ("fast_filter", "decision", "selection"):
        current_counter = Counter({entry["code"]: entry["count"] for entry in current.get(section, [])})
        reference_counter = Counter({entry["code"]: entry["count"] for entry in reference.get(section, [])})
        all_codes = set(current_counter) | set(reference_counter)
        ranked_codes = sorted(
            all_codes,
            key=lambda code: (abs(current_counter[code] - reference_counter[code]), current_counter[code]),
            reverse=True,
        )
        entries = []
        for code in ranked_codes[:limit]:
            entries.append(
                {
                    "code": code,
                    "count": int(current_counter[code]),
                    "delta_vs_full": int(current_counter[code] - reference_counter[code]),
                }
            )
        drift[section] = entries
    return drift


def ranked_frame(base_df: pd.DataFrame, method: str, score_column: str, include_random_repeat: int | None = None) -> pd.DataFrame:
    ranked = base_df.copy()
    ranked["method"] = method
    ranked["ranking_score"] = ranked[score_column]
    ranked["rank"] = np.arange(1, len(ranked) + 1)
    ranked["repeat"] = include_random_repeat if include_random_repeat is not None else 0
    return ranked


def eligible_rows(master_df: pd.DataFrame, keep_hard_filter: bool = True) -> pd.DataFrame:
    if keep_hard_filter:
        return master_df[master_df["pass_fast_filter"] == 1].copy()
    return master_df.copy()


def rank_full_triage(master_df: pd.DataFrame) -> pd.DataFrame:
    ranked = eligible_rows(master_df, keep_hard_filter=True)
    ranked["selected_for_budget"] = (ranked["recommended_bucket"] != "Not Selected").astype(int)
    ranked["recommended_priority_num"] = (
        ranked["recommended_priority"].astype(str).str.extract(r"(\d+)")[0].fillna("9999").astype(int)
    )
    ranked["tier_priority"] = ranked["tier"].map(TIER_PRIORITY).fillna(99)
    ranked = ranked.sort_values(
        ["selected_for_budget", "recommended_priority_num", "tier_priority", "total_score", "activity_score", "safety_score"],
        ascending=[False, True, True, False, False, False],
    ).reset_index(drop=True)
    return ranked_frame(ranked, method="full_triage", score_column="total_score")


def rank_activity_only(master_df: pd.DataFrame) -> pd.DataFrame:
    ranked = eligible_rows(master_df, keep_hard_filter=True).sort_values(
        ["activity_score", "safety_score", "total_score"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    return ranked_frame(ranked, method="activity_only", score_column="activity_score")


def rank_activity_safety_weighted(master_df: pd.DataFrame) -> pd.DataFrame:
    ranked = eligible_rows(master_df, keep_hard_filter=True).copy()
    ranked["activity_safety_weighted_score"] = 0.70 * ranked["activity_score"] + 0.30 * ranked["safety_score"]
    ranked = ranked.sort_values(
        ["activity_safety_weighted_score", "activity_score", "safety_score"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    return ranked_frame(ranked, method="activity_safety_weighted", score_column="activity_safety_weighted_score")


def rank_nearest_neighbor_first(master_df: pd.DataFrame) -> pd.DataFrame:
    ranked = eligible_rows(master_df, keep_hard_filter=True).sort_values(
        ["nearest_identity", "activity_score", "safety_score"],
        ascending=[False, False, False],
    ).reset_index(drop=True)
    return ranked_frame(ranked, method="nearest_neighbor_first", score_column="nearest_identity")


def rank_random_after_hard_filter(master_df: pd.DataFrame, repeat_idx: int, seed: int = 17) -> pd.DataFrame:
    ranked = eligible_rows(master_df, keep_hard_filter=True).copy()
    rng = np.random.default_rng(seed + repeat_idx)
    ranked["random_score"] = rng.random(len(ranked))
    ranked = ranked.sort_values(["random_score"], ascending=[False]).reset_index(drop=True)
    return ranked_frame(ranked, method="random_after_hard_filter", score_column="random_score", include_random_repeat=repeat_idx)


def persist_config_snapshot(config: dict[str, Any], output_dir: Path, name: str) -> Path:
    path = output_dir / f"resolved_config_{name}.yaml"
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle, sort_keys=False)
    return path


def run_pipeline_with_config(
    config: dict[str, Any],
    name: str,
    dataset_path: Path,
    output_dir: Path,
    reference_path: Path | None,
    dataset_df: pd.DataFrame,
) -> tuple[pd.DataFrame, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    config_path = persist_config_snapshot(config, output_dir, name)
    pipeline_output_dir = output_dir / f"pipeline_{name}"
    outputs = run_pipeline(
        input_path=dataset_path,
        output_dir=pipeline_output_dir,
        config_path=config_path,
        reference_path=reference_path,
    )
    master_df = pd.read_csv(outputs["master_table"])
    master_df = merge_labels(master_df, dataset_df)
    master_df = add_novelty_outlier_flag(master_df, config)
    return master_df, config_path


def mark_topk_flags(ranked_df: pd.DataFrame, topk_values: list[int]) -> pd.DataFrame:
    ranked_df = ranked_df.copy()
    for topk in topk_values:
        ranked_df[f"selected_top_{topk}"] = (ranked_df["rank"] <= topk).astype(int)
    return ranked_df


def safe_mean(series: pd.Series) -> float | None:
    if len(series) == 0:
        return None
    value = float(series.mean())
    if math.isnan(value):
        return None
    return value


def binary_auroc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    labels = labels.astype(int)
    positives = labels.sum()
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return None
    order = np.argsort(scores)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(scores) + 1, dtype=float)
    positive_ranks = ranks[labels == 1].sum()
    auc = (positive_ranks - positives * (positives + 1) / 2.0) / (positives * negatives)
    return float(auc)


def binary_auprc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    labels = labels.astype(int)
    positives = labels.sum()
    if positives == 0:
        return None
    order = np.argsort(-scores, kind="mergesort")
    sorted_labels = labels[order]
    cumulative_tp = np.cumsum(sorted_labels)
    precision = cumulative_tp / np.arange(1, len(sorted_labels) + 1)
    ap = float((precision * sorted_labels).sum() / positives)
    return ap


def cliffs_delta(pos_scores: np.ndarray, neg_scores: np.ndarray) -> float | None:
    if len(pos_scores) == 0 or len(neg_scores) == 0:
        return None
    greater = 0
    lower = 0
    for pos_value in pos_scores:
        greater += int((pos_value > neg_scores).sum())
        lower += int((pos_value < neg_scores).sum())
    total = len(pos_scores) * len(neg_scores)
    return float((greater - lower) / total)


def evaluate_topk(
    ranked_df: pd.DataFrame,
    topk: int,
    positive_label_column: str,
    high_risk_label_column: str,
) -> dict[str, Any]:
    topk_df = ranked_df.head(topk)
    return {
        "selected_n": int(len(topk_df)),
        "topk_hit_rate": safe_mean(topk_df[positive_label_column]),
        "topk_high_risk_fraction": safe_mean(topk_df[high_risk_label_column]),
        "topk_cluster_count": int(topk_df["cluster_id"].nunique()),
        "topk_mean_nearest_identity": safe_mean(topk_df["nearest_identity"]),
        "topk_novelty_outlier_rate": safe_mean(topk_df["novelty_outlier_flag"]),
    }


def evaluate_method(
    method_name: str,
    ranked_df: pd.DataFrame,
    full_master_df: pd.DataFrame,
    topk_values: list[int],
    positive_label_column: str,
    high_risk_label_column: str,
    tier_positive: list[str],
) -> dict[str, Any]:
    metrics: dict[str, Any] = {"method": method_name, "topk": {}}
    if method_name == "full_triage":
        overall_positive_rate = safe_mean(full_master_df[positive_label_column])
        tier_mask = full_master_df["tier"].isin(tier_positive)
        tier_positive_rate = safe_mean(full_master_df.loc[tier_mask, positive_label_column])
        metrics["tier_enrichment"] = (
            None
            if overall_positive_rate in (None, 0.0) or tier_positive_rate is None
            else tier_positive_rate / overall_positive_rate
        )
    else:
        metrics["tier_enrichment"] = None

    for topk in topk_values:
        metrics["topk"][str(topk)] = evaluate_topk(
            ranked_df,
            topk=topk,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
        )
    return metrics


def evaluate_classification(
    scored_df: pd.DataFrame,
    primary_score_field: str,
    label_column: str,
    tier_positive: list[str],
    topk_values: list[int],
) -> dict[str, Any]:
    sorted_df = scored_df.sort_values(primary_score_field, ascending=False).reset_index(drop=True)
    labels = sorted_df[label_column].to_numpy(dtype=int)
    scores = sorted_df[primary_score_field].to_numpy(dtype=float)
    pos_scores = scores[labels == 1]
    neg_scores = scores[labels == 0]

    overall_positive_rate = safe_mean(scored_df[label_column])
    tier_mask = scored_df["tier"].isin(tier_positive)
    tier_positive_rate = safe_mean(scored_df.loc[tier_mask, label_column])

    metrics: dict[str, Any] = {
        "primary_score_field": primary_score_field,
        "auroc": binary_auroc(labels, scores),
        "auprc": binary_auprc(labels, scores),
        "pos_score_mean": None if len(pos_scores) == 0 else float(np.mean(pos_scores)),
        "neg_score_mean": None if len(neg_scores) == 0 else float(np.mean(neg_scores)),
        "cliffs_delta": cliffs_delta(pos_scores, neg_scores),
        "tier_enrichment": None
        if overall_positive_rate in (None, 0.0) or tier_positive_rate is None
        else tier_positive_rate / overall_positive_rate,
        "topk": {},
    }
    for topk in topk_values:
        topk_df = sorted_df.head(topk)
        metrics["topk"][str(topk)] = {
            "selected_n": int(len(topk_df)),
            "topk_amp_precision": safe_mean(topk_df[label_column]),
        }
    return metrics


def aggregate_random_metrics(run_metrics: list[dict[str, Any]], topk_values: list[int]) -> dict[str, Any]:
    aggregate: dict[str, Any] = {"method": "random_after_hard_filter", "tier_enrichment": None, "topk": {}}
    for topk in topk_values:
        topk_key = str(topk)
        aggregate["topk"][topk_key] = {}
        metric_names = run_metrics[0]["topk"][topk_key].keys() if run_metrics else []
        for metric_name in metric_names:
            values = [run["topk"][topk_key][metric_name] for run in run_metrics if run["topk"][topk_key][metric_name] is not None]
            if not values:
                aggregate["topk"][topk_key][metric_name] = {"mean": None, "std": None}
                continue
            aggregate["topk"][topk_key][metric_name] = {
                "mean": float(np.mean(values)),
                "std": float(np.std(values)),
            }
    return aggregate


def to_builtin(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: to_builtin(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [to_builtin(inner) for inner in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        if math.isnan(float(value)):
            return None
        return float(value)
    return value


def format_metric(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, dict) and {"mean", "std"} <= set(value.keys()):
        if value["mean"] is None:
            return "n/a"
        return f"{value['mean']:.3f} +/- {value['std']:.3f}"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def build_summary_markdown(
    manifest_path: Path,
    manifest: dict[str, Any],
    config: dict[str, Any],
    full_metrics: dict[str, Any],
    baseline_metrics: dict[str, Any],
    topk_values: list[int],
) -> str:
    lines = [
        f"# Validation Summary: {manifest['name']}",
        "",
        "## Config",
        f"- manifest: `{manifest_path}`",
        f"- scoring config: `{manifest['pipeline']['config_path']}`",
        f"- drop_exact_reference_match: `{config['reference_handling']['drop_exact_reference_match']}`",
        f"- exact_match_identity: `{config['reference_handling']['exact_match_identity']}`",
        f"- consistency_penalty: `{config['weights']['consistency_penalty']}`",
        "",
    ]

    if full_metrics.get("tier_enrichment") is not None:
        lines.extend(
            [
                "## Tier Enrichment",
                f"- full triage tier enrichment: `{full_metrics['tier_enrichment']:.3f}`",
                "",
            ]
        )

    ordered_methods = ["full_triage", "activity_only", "activity_safety_weighted", "random_after_hard_filter", "nearest_neighbor_first"]
    method_lookup: dict[str, Any] = {"full_triage": full_metrics, **baseline_metrics}

    for topk in topk_values:
        topk_key = str(topk)
        lines.extend(
            [
                f"## Top-{topk} Results",
                "| Method | Hit rate | High-risk frac | Cluster count | Mean nearest identity | Novelty outlier rate |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for method_name in ordered_methods:
            metrics = method_lookup.get(method_name)
            if metrics is None:
                continue
            topk_metrics = metrics["topk"][topk_key]
            lines.append(
                "| "
                + " | ".join(
                    [
                        method_name,
                        format_metric(topk_metrics["topk_hit_rate"]),
                        format_metric(topk_metrics["topk_high_risk_fraction"]),
                        format_metric(topk_metrics["topk_cluster_count"]),
                        format_metric(topk_metrics["topk_mean_nearest_identity"]),
                        format_metric(topk_metrics["topk_novelty_outlier_rate"]),
                    ]
                )
                + " |"
            )
        lines.append("")

    lines.extend(["## Interpretation"])
    activity_only_metrics = baseline_metrics.get("activity_only", {})
    random_metrics = baseline_metrics.get("random_after_hard_filter", {})
    for topk in topk_values:
        topk_key = str(topk)
        full_topk = full_metrics["topk"][topk_key]
        activity_topk = activity_only_metrics.get("topk", {}).get(topk_key, {})
        random_topk = random_metrics.get("topk", {}).get(topk_key, {})
        if activity_topk:
            hit_delta = None
            risk_delta = None
            if full_topk["topk_hit_rate"] is not None and activity_topk["topk_hit_rate"] is not None:
                hit_delta = full_topk["topk_hit_rate"] - activity_topk["topk_hit_rate"]
            if full_topk["topk_high_risk_fraction"] is not None and activity_topk["topk_high_risk_fraction"] is not None:
                risk_delta = full_topk["topk_high_risk_fraction"] - activity_topk["topk_high_risk_fraction"]
            lines.append(
                f"- Top-{topk}: full triage hit-rate delta vs `activity_only` = `{format_metric(hit_delta)}`, "
                f"high-risk delta = `{format_metric(risk_delta)}`."
            )
        if random_topk:
            random_hit = random_topk["topk_hit_rate"]["mean"]
            full_hit = full_topk["topk_hit_rate"]
            if full_hit is not None and random_hit is not None:
                lines.append(
                    f"- Top-{topk}: full triage hit rate `{full_hit:.3f}` vs random-after-filter mean `{random_hit:.3f}`."
                )
    return "\n".join(lines) + "\n"


def build_delta_section(
    full_metrics: dict[str, Any],
    baseline_metrics: dict[str, Any],
    topk_values: list[int],
) -> list[str]:
    lines = ["## Delta vs Activity-Only Baseline"]
    for topk in topk_values:
        topk_key = str(topk)
        activity_topk = baseline_metrics.get("activity_only", {}).get("topk", {}).get(topk_key, {})
        full_topk = full_metrics["topk"][topk_key]
        if not activity_topk:
            continue
        hit_delta = None
        risk_delta = None
        cluster_delta = None
        identity_delta = None
        if full_topk["topk_hit_rate"] is not None and activity_topk["topk_hit_rate"] is not None:
            hit_delta = full_topk["topk_hit_rate"] - activity_topk["topk_hit_rate"]
        if full_topk["topk_high_risk_fraction"] is not None and activity_topk["topk_high_risk_fraction"] is not None:
            risk_delta = full_topk["topk_high_risk_fraction"] - activity_topk["topk_high_risk_fraction"]
        if full_topk["topk_cluster_count"] is not None and activity_topk["topk_cluster_count"] is not None:
            cluster_delta = full_topk["topk_cluster_count"] - activity_topk["topk_cluster_count"]
        if full_topk["topk_mean_nearest_identity"] is not None and activity_topk["topk_mean_nearest_identity"] is not None:
            identity_delta = full_topk["topk_mean_nearest_identity"] - activity_topk["topk_mean_nearest_identity"]

        lines.extend(
            [
                f"### Top-{topk}",
                "| Method | Delta hit rate | Delta high-risk frac | Delta cluster count | Delta mean nearest identity |",
                "|---|---:|---:|---:|---:|",
                f"| full_triage | {format_metric(hit_delta)} | {format_metric(risk_delta)} | {format_metric(cluster_delta)} | {format_metric(identity_delta)} |",
                "",
            ]
        )
    return lines


def build_ablation_delta_tables(
    full_metrics: dict[str, Any],
    ablation_results: dict[str, dict[str, Any]],
    topk_values: list[int],
) -> list[str]:
    if not ablation_results:
        return []
    primary_topk = str(topk_values[0])
    secondary_topk = str(topk_values[1]) if len(topk_values) > 1 else primary_topk
    lines = [
        "## Delta vs Full Triage",
        "| Ablation | Delta Top-12 hit rate | Delta Top-24 hit rate | Delta Top-12 high-risk frac | Delta Top-12 cluster count | Delta Top-12 mean nearest identity |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, payload in ablation_results.items():
        metrics = payload["metrics"]
        p_top = metrics["topk"][primary_topk]
        s_top = metrics["topk"][secondary_topk]
        f_primary = full_metrics["topk"][primary_topk]
        f_secondary = full_metrics["topk"][secondary_topk]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_metric(p_top["topk_hit_rate"] - f_primary["topk_hit_rate"]),
                    format_metric(s_top["topk_hit_rate"] - f_secondary["topk_hit_rate"]),
                    format_metric(p_top["topk_high_risk_fraction"] - f_primary["topk_high_risk_fraction"]),
                    format_metric(p_top["topk_cluster_count"] - f_primary["topk_cluster_count"]),
                    format_metric(p_top["topk_mean_nearest_identity"] - f_primary["topk_mean_nearest_identity"]),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def build_selection_behavior_table(
    full_behavior: dict[str, int],
    ablation_results: dict[str, dict[str, Any]],
) -> list[str]:
    if not ablation_results:
        return []
    lines = [
        "## Selection Behavior Shift",
        "| Ablation | Delta Tier 1 count | Delta recommended synthesize count | Delta Safety-First count | Delta Novelty-First count | Delta Diversity-Representative count |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, payload in ablation_results.items():
        behavior = payload["selection_behavior"]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    str(behavior["tier_1_count"] - full_behavior["tier_1_count"]),
                    str(behavior["recommended_synthesize_count"] - full_behavior["recommended_synthesize_count"]),
                    str(behavior["safety_first_count"] - full_behavior["safety_first_count"]),
                    str(behavior["novelty_first_count"] - full_behavior["novelty_first_count"]),
                    str(behavior["diversity_representative_count"] - full_behavior["diversity_representative_count"]),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def build_budget_fill_section(
    budget_fill: dict[str, Any],
    topk_values: list[int],
) -> list[str]:
    lines = [
        "## Budget Fill Summary",
        f"- requested budget: `{budget_fill['requested_budget']}`",
        f"- actual selected-for-budget count: `{budget_fill['selected_for_budget_count']}`",
        f"- recommend-round-1-synthesis count: `{budget_fill['recommended_synthesize_count']}`",
        "",
        "| Top-k window | Ranked rows | Selected-for-budget rows | Spillover not-selected rows | Recommend synthesize rows |",
        "|---|---:|---:|---:|---:|",
    ]
    for topk in topk_values:
        payload = budget_fill["topk"][str(topk)]
        lines.append(
            "| "
            + " | ".join(
                [
                    str(topk),
                    str(payload["rank_window_n"]),
                    str(payload["selected_for_budget_n"]),
                    str(payload["spillover_not_selected_n"]),
                    str(payload["recommend_synthesize_n"]),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def format_reason_drift_entries(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return "n/a"
    return ", ".join(f"{entry['code']} ({entry['count']}, delta {entry['delta_vs_full']:+d})" for entry in entries)


def build_reason_drift_section(ablation_results: dict[str, dict[str, Any]]) -> list[str]:
    if not ablation_results:
        return []
    lines = [
        "## Reason-Code Drift",
        "| Ablation | Top fast-filter drift | Top decision drift | Top selection drift |",
        "|---|---|---|---|",
    ]
    for name, payload in ablation_results.items():
        drift = payload["reason_code_drift"]
        lines.append(
            "| "
            + " | ".join(
                [
                    name,
                    format_reason_drift_entries(drift["fast_filter"]),
                    format_reason_drift_entries(drift["decision"]),
                    format_reason_drift_entries(drift["selection"]),
                ]
            )
            + " |"
        )
    lines.append("")
    return lines


def format_reason_summary_entries(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return "n/a"
    return ", ".join(f"{entry['code']} ({entry['count']})" for entry in entries)


def build_reason_summary_section(reason_summary: dict[str, list[dict[str, Any]]]) -> list[str]:
    return [
        "## Reason-Code Baseline",
        f"- Top fast-filter reasons: {format_reason_summary_entries(reason_summary['fast_filter'])}",
        f"- Top decision reasons in Tier 1 / Tier 2: {format_reason_summary_entries(reason_summary['decision'])}",
        f"- Top selection reasons among recommended candidates: {format_reason_summary_entries(reason_summary['selection'])}",
        "",
    ]


def build_archetype_baseline_section(archetype_profile_full: dict[str, dict[str, int]]) -> list[str]:
    if not archetype_profile_full:
        return []
    lines = [
        "## Archetype Allocation Baseline",
        "| Archetype | Selected count | Recommend synthesize count |",
        "|---|---:|---:|",
    ]
    for archetype in ARCHETYPE_ORDER:
        if archetype not in archetype_profile_full:
            continue
        payload = archetype_profile_full[archetype]
        lines.append(f"| {archetype} | {payload['selected_count']} | {payload['recommend_synthesize_count']} |")
    lines.append("")
    return lines


def build_archetype_shift_section(
    archetype_profile_full: dict[str, dict[str, int]],
    ablation_results: dict[str, dict[str, Any]],
) -> list[str]:
    if not archetype_profile_full or not ablation_results:
        return []
    lines = [
        "## Archetype Delta vs Full Triage",
        "| Ablation | balanced_good | risky_high_activity | novel_weird | exact_known | near_known | cluster_crowding | safe_but_weaker | garbage |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, payload in ablation_results.items():
        archetype_profile_current = payload.get("archetype_profile", {})
        row = [name]
        for archetype in ARCHETYPE_ORDER:
            full_count = archetype_profile_full.get(archetype, {}).get("selected_count", 0)
            current_count = archetype_profile_current.get(archetype, {}).get("selected_count", 0)
            row.append(str(current_count - full_count))
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    return lines


def build_archetype_selection_table(
    full_counts: dict[str, int],
    baseline_counts: dict[str, dict[str, int]],
    ablation_counts: dict[str, dict[str, int]],
) -> list[str]:
    if not full_counts:
        return []
    lines = [
        "## Archetype Selection Shift",
        "| Method | balanced_good | risky_high_activity | novel_weird | exact_known | near_known | cluster_crowding | safe_but_weaker | garbage |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    ordered_rows: list[tuple[str, dict[str, int]]] = [("full_triage", full_counts)]
    for method_name in ("activity_only", "activity_safety_weighted", "nearest_neighbor_first"):
        if method_name in baseline_counts:
            ordered_rows.append((method_name, baseline_counts[method_name]))
    for name, counts in ablation_counts.items():
        ordered_rows.append((name, counts))

    for method_name, counts in ordered_rows:
        row = [method_name]
        for archetype in ARCHETYPE_ORDER:
            row.append(str(counts.get(archetype, 0)))
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    return lines


def build_mechanism_attribution_section(
    full_metrics: dict[str, Any],
    full_archetype_counts: dict[str, int],
    ablation_results: dict[str, dict[str, Any]],
    topk_values: list[int],
) -> list[str]:
    if not ablation_results:
        return []

    primary_topk = str(topk_values[0])
    lines = ["## Mechanism Attribution"]

    def add_line(name: str, label: str, metric_key: str, archetype_key: str | None = None, extra_key: str | None = None) -> None:
        payload = ablation_results.get(name)
        if payload is None:
            return
        current_topk = payload["metrics"]["topk"][primary_topk]
        full_topk = full_metrics["topk"][primary_topk]
        metric_delta = current_topk[metric_key] - full_topk[metric_key]
        parts = [f"{label} (`{name}`): Top-{primary_topk} `{metric_key}` delta `{format_metric(metric_delta)}`"]
        current_counts = payload.get("archetype_budget_counts", {})
        if archetype_key is not None:
            archetype_delta = current_counts.get(archetype_key, 0) - full_archetype_counts.get(archetype_key, 0)
            parts.append(f"`{archetype_key}` delta `{archetype_delta:+d}`")
        if extra_key is not None:
            extra_delta = current_counts.get(extra_key, 0) - full_archetype_counts.get(extra_key, 0)
            parts.append(f"`{extra_key}` delta `{extra_delta:+d}`")
        lines.append("- " + "; ".join(parts) + ".")

    add_line("no_safety", "Safety control", "topk_high_risk_fraction", archetype_key="risky_high_activity")
    add_line("no_novelty", "Novelty control", "topk_mean_nearest_identity", archetype_key="near_known")
    add_line("no_clustering", "Diversity control", "topk_cluster_count", archetype_key="cluster_crowding")

    for reference_name in (
        "reference_control_exact_filter_off",
        "reference_control_near_duplicate_off",
        "reference_control_both_off",
        "reference_control_both_off_no_bucket_bias",
    ):
        add_line(
            reference_name,
            "Reference-collapse control",
            "topk_mean_nearest_identity",
            archetype_key="exact_known",
            extra_key="near_known",
        )

    lines.append("")
    return lines


def build_budget_protection_summary(
    full_metrics: dict[str, Any],
    full_archetype_counts: dict[str, int],
    ablation_results: dict[str, dict[str, Any]],
    topk_values: list[int],
) -> list[str]:
    if not ablation_results:
        return []

    primary_topk = str(topk_values[0])
    lines = ["## Budget Protection Summary"]

    def topk_metric_delta(name: str, metric_key: str) -> float | None:
        payload = ablation_results.get(name)
        if payload is None:
            return None
        current_value = payload["metrics"]["topk"][primary_topk][metric_key]
        full_value = full_metrics["topk"][primary_topk][metric_key]
        if current_value is None or full_value is None:
            return None
        return current_value - full_value

    def archetype_delta(name: str, archetype_key: str) -> int | None:
        payload = ablation_results.get(name)
        if payload is None:
            return None
        current_counts = payload.get("archetype_budget_counts", {})
        return current_counts.get(archetype_key, 0) - full_archetype_counts.get(archetype_key, 0)

    if "no_safety" in ablation_results:
        lines.append(
            "- Safety control protects against risky-high-activity leakage: "
            f"`no_safety` changes Top-{primary_topk} high-risk fraction by "
            f"`{format_metric(topk_metric_delta('no_safety', 'topk_high_risk_fraction'))}` and "
            f"`risky_high_activity` by `{archetype_delta('no_safety', 'risky_high_activity'):+d}`."
        )

    if "no_novelty" in ablation_results:
        lines.append(
            "- Novelty control protects against reference-collapse: "
            f"`no_novelty` changes Top-{primary_topk} mean nearest identity by "
            f"`{format_metric(topk_metric_delta('no_novelty', 'topk_mean_nearest_identity'))}` and "
            f"`near_known` by `{archetype_delta('no_novelty', 'near_known'):+d}`."
        )

    if "no_clustering" in ablation_results:
        lines.append(
            "- Clustering control protects against family crowding: "
            f"`no_clustering` changes Top-{primary_topk} cluster count by "
            f"`{format_metric(topk_metric_delta('no_clustering', 'topk_cluster_count'))}` and "
            f"`cluster_crowding` by `{archetype_delta('no_clustering', 'cluster_crowding'):+d}`."
        )

    reference_exact_only = "reference_control_exact_filter_off" in ablation_results
    reference_near_only = "reference_control_near_duplicate_off" in ablation_results
    reference_both = "reference_control_both_off" in ablation_results
    reference_score_only = "reference_control_both_off_no_bucket_bias" in ablation_results
    if reference_exact_only or reference_near_only or reference_both or reference_score_only:
        parts: list[str] = []
        if reference_exact_only:
            parts.append(
                "exact-filter-off "
                f"`exact_known {archetype_delta('reference_control_exact_filter_off', 'exact_known'):+d}`"
            )
        if reference_near_only:
            parts.append(
                "near-duplicate-off "
                f"`exact_known {archetype_delta('reference_control_near_duplicate_off', 'exact_known'):+d}`"
            )
        if reference_both:
            parts.append(
                "both-off "
                f"`exact_known {archetype_delta('reference_control_both_off', 'exact_known'):+d}`"
            )
        if reference_score_only:
            parts.append(
                "both-off-no-bucket-bias "
                f"`exact_known {archetype_delta('reference_control_both_off_no_bucket_bias', 'exact_known'):+d}`, "
                f"`near_known {archetype_delta('reference_control_both_off_no_bucket_bias', 'near_known'):+d}`"
            )
        lines.append(
            "- Reference control is multi-layer rather than single-gate: "
            + "; ".join(parts)
            + "."
        )

    lines.append("")
    return lines


def build_classification_summary_markdown(
    manifest_path: Path,
    manifest: dict[str, Any],
    config: dict[str, Any],
    metrics: dict[str, Any],
    topk_values: list[int],
) -> str:
    lines = [
        f"# Validation Summary: {manifest['name']}",
        "",
        "## Config",
        f"- manifest: `{manifest_path}`",
        f"- scoring config: `{manifest['pipeline']['config_path']}`",
        f"- primary score field: `{metrics['primary_score_field']}`",
        f"- drop_exact_reference_match: `{config['reference_handling']['drop_exact_reference_match']}`",
        f"- exact_match_identity: `{config['reference_handling']['exact_match_identity']}`",
        f"- consistency_penalty: `{config['weights']['consistency_penalty']}`",
        "",
        "## Main Metrics",
        f"- AUROC: `{format_metric(metrics['auroc'])}`",
        f"- AUPRC: `{format_metric(metrics['auprc'])}`",
        f"- Positive score mean: `{format_metric(metrics['pos_score_mean'])}`",
        f"- Negative score mean: `{format_metric(metrics['neg_score_mean'])}`",
        f"- Cliff's delta: `{format_metric(metrics['cliffs_delta'])}`",
        f"- Tier enrichment: `{format_metric(metrics['tier_enrichment'])}`",
        "",
        "## Top-k Precision",
        "| Top-k | AMP precision |",
        "|---|---:|",
    ]
    for topk in topk_values:
        lines.append(f"| {topk} | {format_metric(metrics['topk'][str(topk)]['topk_amp_precision'])} |")
    lines.extend(
        [
            "",
            "## Interpretation",
            "- This benchmark checks whether the primary activity-oriented score separates curated AMP positives from matched decoys / non-AMP controls.",
            "- The bundled dataset is a minimal seed benchmark for regression testing and method-direction checks, not a publication-grade benchmark.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    repo_root = REPO_ROOT
    manifest_path = resolve_path(args.manifest, repo_root=repo_root, manifest_dir=Path.cwd())
    if manifest_path is None:
        raise ValueError("Manifest path is required.")
    manifest = load_manifest(manifest_path)
    manifest_dir = manifest_path.parent

    config_path = resolve_path(manifest["pipeline"]["config_path"], repo_root, manifest_dir)
    dataset_path = resolve_path(manifest["dataset_csv"], repo_root, manifest_dir)
    reference_path = resolve_path(manifest.get("reference_csv"), repo_root, manifest_dir)
    output_dir_value = args.output if args.output else manifest["report"]["output_dir"]
    output_dir = resolve_output_dir(output_dir_value, repo_root)
    output_dir.mkdir(parents=True, exist_ok=True)

    base_config = load_config(config_path)
    config = apply_override_map(base_config, manifest.get("pipeline", {}).get("overrides", {}))
    dataset_df = pd.read_csv(dataset_path)
    master_df, full_config_snapshot = run_pipeline_with_config(
        config=config,
        name="full",
        dataset_path=dataset_path,
        output_dir=output_dir,
        reference_path=reference_path,
        dataset_df=dataset_df,
    )

    evaluation_cfg = manifest["evaluation"]
    topk_values = [int(value) for value in evaluation_cfg["topk"]]
    positive_label_column = evaluation_cfg["positive_label_column"]
    tier_positive = evaluation_cfg["tier_positive"]

    predictions_main_path = output_dir / "predictions_main.csv"
    predictions_baselines_path = output_dir / "predictions_baselines.csv"
    predictions_ablations_path = output_dir / "predictions_ablations.csv"
    metrics_path = output_dir / "metrics.json"
    ablation_metrics_path = output_dir / "ablation_metrics.json"
    summary_path = output_dir / "summary.md"
    manifest_copy_path = output_dir / "used_manifest.yaml"

    if manifest["task_type"] == "classification":
        primary_score_field = evaluation_cfg["primary_score_field"]
        sorted_df = master_df.sort_values(primary_score_field, ascending=False).reset_index(drop=True)
        sorted_df["rank"] = np.arange(1, len(sorted_df) + 1)
        full_metrics = evaluate_classification(
            scored_df=master_df,
            primary_score_field=primary_score_field,
            label_column=positive_label_column,
            tier_positive=tier_positive,
            topk_values=topk_values,
        )
        sorted_df.to_csv(predictions_main_path, index=False)
        pd.DataFrame().to_csv(predictions_baselines_path, index=False)
        with metrics_path.open("w", encoding="utf-8") as handle:
            json.dump(
                to_builtin(
                    {
                        "manifest": manifest,
                        "classification": full_metrics,
                        "resolved_config_full": str(full_config_snapshot),
                    }
                ),
                handle,
                indent=2,
            )
        summary_text = build_classification_summary_markdown(
            manifest_path=manifest_path,
            manifest=manifest,
            config=config,
            metrics=full_metrics,
            topk_values=topk_values,
        )
        summary_path.write_text(summary_text, encoding="utf-8")
        shutil.copyfile(manifest_path, manifest_copy_path)
        print(f"Validation summary: {summary_path}")
        print(f"Metrics JSON: {metrics_path}")
        print(f"Classification predictions: {predictions_main_path}")
        return

    high_risk_label_column = evaluation_cfg["high_risk_label_column"]
    selection_budget_value = int(config["selection"]["candidate_batch_size"])

    full_ranked = mark_topk_flags(rank_full_triage(master_df), topk_values)
    full_metrics = evaluate_method(
        method_name="full_triage",
        ranked_df=full_ranked,
        full_master_df=master_df,
        topk_values=topk_values,
        positive_label_column=positive_label_column,
        high_risk_label_column=high_risk_label_column,
        tier_positive=tier_positive,
    )

    deterministic_baselines = {
        "activity_only": mark_topk_flags(rank_activity_only(master_df), topk_values),
        "activity_safety_weighted": mark_topk_flags(rank_activity_safety_weighted(master_df), topk_values),
        "nearest_neighbor_first": mark_topk_flags(rank_nearest_neighbor_first(master_df), topk_values),
    }

    baseline_metrics: dict[str, Any] = {}
    baseline_frames: list[pd.DataFrame] = []
    for method_name, ranked_df in deterministic_baselines.items():
        baseline_metrics[method_name] = evaluate_method(
            method_name=method_name,
            ranked_df=ranked_df,
            full_master_df=master_df,
            topk_values=topk_values,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
            tier_positive=tier_positive,
        )
        baseline_frames.append(ranked_df)

    random_repeats = int(evaluation_cfg.get("random_repeats", 100))
    random_runs: list[pd.DataFrame] = []
    random_run_metrics: list[dict[str, Any]] = []
    for repeat_idx in range(random_repeats):
        ranked_df = mark_topk_flags(rank_random_after_hard_filter(master_df, repeat_idx=repeat_idx), topk_values)
        random_runs.append(ranked_df)
        random_run_metrics.append(
            evaluate_method(
                method_name="random_after_hard_filter",
                ranked_df=ranked_df,
                full_master_df=master_df,
                topk_values=topk_values,
                positive_label_column=positive_label_column,
                high_risk_label_column=high_risk_label_column,
                tier_positive=tier_positive,
            )
        )
    baseline_metrics["random_after_hard_filter"] = aggregate_random_metrics(random_run_metrics, topk_values)
    baseline_frames.extend(random_runs)

    full_behavior = selection_behavior(master_df)
    full_reason_summary = reason_code_summary(master_df)
    full_archetype_profile = archetype_profile(master_df)
    full_archetype_budget_counts = archetype_budget_counts(full_ranked, selection_budget_value)
    full_budget_fill = budget_fill_profile(full_ranked, master_df, topk_values, selection_budget_value)

    ablation_results: dict[str, dict[str, Any]] = {}
    ablation_frames: list[pd.DataFrame] = []
    baseline_archetype_budget_counts = {
        method_name: archetype_budget_counts(ranked_df, selection_budget_value)
        for method_name, ranked_df in deterministic_baselines.items()
    }
    for ablation in manifest.get("ablations", []):
        ablation_name = str(ablation["name"])
        ablation_config = apply_override_map(config, ablation.get("overrides", {}))
        ablation_master_df, ablation_config_snapshot = run_pipeline_with_config(
            config=ablation_config,
            name=ablation_name,
            dataset_path=dataset_path,
            output_dir=output_dir,
            reference_path=reference_path,
            dataset_df=dataset_df,
        )
        ablation_ranked = mark_topk_flags(rank_full_triage(ablation_master_df), topk_values)
        ablation_ranked["method"] = ablation_name
        ablation_metrics = evaluate_method(
            method_name=ablation_name,
            ranked_df=ablation_ranked,
            full_master_df=ablation_master_df,
            topk_values=topk_values,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
            tier_positive=tier_positive,
        )
        ablation_behavior = selection_behavior(ablation_master_df)
        ablation_reason_summary = reason_code_summary(ablation_master_df)
        ablation_archetype_profile = archetype_profile(ablation_master_df)
        ablation_budget_counts = archetype_budget_counts(
            ablation_ranked,
            int(ablation_config["selection"]["candidate_batch_size"]),
        )
        ablation_results[ablation_name] = {
            "overrides": ablation.get("overrides", {}),
            "metrics": ablation_metrics,
            "selection_behavior": ablation_behavior,
            "reason_code_summary": ablation_reason_summary,
            "reason_code_drift": reason_code_drift(ablation_reason_summary, full_reason_summary),
            "archetype_profile": ablation_archetype_profile,
            "archetype_budget_counts": ablation_budget_counts,
            "resolved_config": str(ablation_config_snapshot),
        }
        ablation_frames.append(ablation_ranked)

    full_ranked.to_csv(predictions_main_path, index=False)
    pd.concat(baseline_frames, ignore_index=True).to_csv(predictions_baselines_path, index=False)
    pd.concat(ablation_frames, ignore_index=True).to_csv(predictions_ablations_path, index=False) if ablation_frames else pd.DataFrame().to_csv(predictions_ablations_path, index=False)
    with metrics_path.open("w", encoding="utf-8") as handle:
        json.dump(
            to_builtin(
                {
                    "manifest": manifest,
                    "full_triage": full_metrics,
                    "baselines": baseline_metrics,
                    "selection_behavior": full_behavior,
                    "reason_code_summary": full_reason_summary,
                    "archetype_profile": full_archetype_profile,
                    "archetype_budget_counts": full_archetype_budget_counts,
                    "budget_fill": full_budget_fill,
                    "resolved_config_full": str(full_config_snapshot),
                }
            ),
            handle,
            indent=2,
        )
    with ablation_metrics_path.open("w", encoding="utf-8") as handle:
        json.dump(
            to_builtin(
                {
                    "manifest": manifest,
                    "ablations": ablation_results,
                }
            ),
            handle,
            indent=2,
        )
    summary_text = build_summary_markdown(
        manifest_path=manifest_path,
        manifest=manifest,
        config=config,
        full_metrics=full_metrics,
        baseline_metrics=baseline_metrics,
        topk_values=topk_values,
    )
    summary_text += "\n" + "\n".join(build_delta_section(full_metrics, baseline_metrics, topk_values)) + "\n"
    summary_text += "\n" + "\n".join(build_budget_fill_section(full_budget_fill, topk_values)) + "\n"
    summary_text += "\n" + "\n".join(build_reason_summary_section(full_reason_summary)) + "\n"
    summary_text += "\n" + "\n".join(build_ablation_delta_tables(full_metrics, ablation_results, topk_values)) + "\n"
    summary_text += "\n" + "\n".join(build_selection_behavior_table(full_behavior, ablation_results)) + "\n"
    summary_text += "\n" + "\n".join(
        build_archetype_selection_table(
            full_archetype_budget_counts,
            baseline_archetype_budget_counts,
            {name: payload["archetype_budget_counts"] for name, payload in ablation_results.items()},
        )
    ) + "\n"
    summary_text += "\n" + "\n".join(build_archetype_baseline_section(full_archetype_profile)) + "\n"
    summary_text += "\n" + "\n".join(build_archetype_shift_section(full_archetype_profile, ablation_results)) + "\n"
    summary_text += "\n" + "\n".join(
        build_mechanism_attribution_section(
            full_metrics,
            full_archetype_budget_counts,
            ablation_results,
            topk_values,
        )
    ) + "\n"
    summary_text += "\n" + "\n".join(
        build_budget_protection_summary(
            full_metrics,
            full_archetype_budget_counts,
            ablation_results,
            topk_values,
        )
    ) + "\n"
    summary_text += "\n" + "\n".join(build_reason_drift_section(ablation_results)) + "\n"
    summary_path.write_text(summary_text, encoding="utf-8")
    shutil.copyfile(manifest_path, manifest_copy_path)

    print(f"Validation summary: {summary_path}")
    print(f"Metrics JSON: {metrics_path}")
    print(f"Ablation metrics JSON: {ablation_metrics_path}")
    print(f"Full triage predictions: {predictions_main_path}")
    print(f"Baseline predictions: {predictions_baselines_path}")
    print(f"Ablation predictions: {predictions_ablations_path}")


if __name__ == "__main__":
    main()
