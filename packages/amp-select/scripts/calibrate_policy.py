from __future__ import annotations

import argparse
import copy
import itertools
import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.run_validation import (
    apply_override_map,
    evaluate_method,
    load_config,
    load_manifest,
    mark_topk_flags,
    rank_activity_only,
    rank_full_triage,
    resolve_output_dir,
    resolve_path,
    run_pipeline_with_config,
    to_builtin,
)

LEAKAGE_ARCHETYPES = ["garbage", "risky_high_activity", "novel_weird", "exact_known"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calibrate AMP-Select policy on a held-out validation split.")
    parser.add_argument("--manifest", required=True, help="Path to a calibration manifest YAML file.")
    parser.add_argument("--output", help="Override manifest report.output_dir.")
    return parser.parse_args()


def expand_search_space(search_space: dict[str, list[Any]]) -> list[dict[str, Any]]:
    keys = list(search_space.keys())
    if not keys:
        return [{}]
    values_product = itertools.product(*(search_space[key] for key in keys))
    candidates: list[dict[str, Any]] = []
    for values in values_product:
        candidates.append(dict(zip(keys, values)))
    return candidates


def archetype_fraction(ranked_df: pd.DataFrame, topk: int, archetype: str) -> float:
    top_df = ranked_df.head(topk)
    if len(top_df) == 0 or "archetype" not in top_df.columns:
        return 0.0
    return float((top_df["archetype"] == archetype).mean())


def budget_fill_metrics(ranked_df: pd.DataFrame, topk_values: list[int], requested_budget: int) -> dict[str, Any]:
    if "selected_for_budget" not in ranked_df.columns:
        selected_mask = pd.Series([1] * len(ranked_df), index=ranked_df.index)
    else:
        selected_mask = ranked_df["selected_for_budget"].fillna(0).astype(int)
    selected_total = int(selected_mask.sum())
    payload: dict[str, Any] = {
        "requested_budget": int(requested_budget),
        "selected_for_budget_count": selected_total,
        "fill_rate": 0.0 if requested_budget <= 0 else float(selected_total) / float(requested_budget),
        "topk": {},
    }
    for topk in topk_values:
        top_df = ranked_df.head(topk)
        selected_n = int(top_df["selected_for_budget"].fillna(0).astype(int).sum()) if "selected_for_budget" in top_df.columns else int(len(top_df))
        spillover_n = int(len(top_df) - selected_n)
        payload["topk"][str(topk)] = {
            "selected_for_budget_n": selected_n,
            "spillover_n": spillover_n,
            "spillover_fraction": 0.0 if topk <= 0 else float(spillover_n) / float(topk),
        }
    return payload


def compute_policy_utility(
    metrics: dict[str, Any],
    ranked_df: pd.DataFrame,
    topk_values: list[int],
    objective: dict[str, Any],
) -> tuple[float, dict[str, float]]:
    coefficients = objective["coefficients"]
    requested_budget = int(objective.get("requested_budget", max(topk_values)))
    fill_metrics = budget_fill_metrics(ranked_df, topk_values, requested_budget)
    topk_weights = {int(key): float(value) for key, value in objective["topk_weights"].items()}
    components: dict[str, float] = {}
    total_utility = coefficients.get("fill_rate", 0.0) * float(fill_metrics["fill_rate"])
    components["fill_rate"] = round(float(fill_metrics["fill_rate"]), 6)

    for topk in topk_values:
        topk_key = str(topk)
        top_metrics = metrics["topk"][topk_key]
        cluster_fraction = float(top_metrics["topk_cluster_count"]) / float(topk) if topk else 0.0
        topk_utility = (
            coefficients.get("hit_rate", 0.0) * float(top_metrics["topk_hit_rate"])
            - coefficients.get("high_risk_fraction", 0.0) * float(top_metrics["topk_high_risk_fraction"])
            - coefficients.get("mean_nearest_identity", 0.0) * float(top_metrics["topk_mean_nearest_identity"])
            + coefficients.get("cluster_fraction", 0.0) * cluster_fraction
            - coefficients.get("spillover_fraction", 0.0) * float(fill_metrics["topk"][topk_key]["spillover_fraction"])
            - coefficients.get("garbage_fraction", 0.0) * archetype_fraction(ranked_df, topk, "garbage")
            - coefficients.get("risky_high_activity_fraction", 0.0) * archetype_fraction(ranked_df, topk, "risky_high_activity")
            - coefficients.get("novel_weird_fraction", 0.0) * archetype_fraction(ranked_df, topk, "novel_weird")
            - coefficients.get("exact_known_fraction", 0.0) * archetype_fraction(ranked_df, topk, "exact_known")
        )
        weighted_utility = float(topk_weights.get(topk, 1.0)) * topk_utility
        components[f"top{topk}_utility"] = round(topk_utility, 6)
        components[f"top{topk}_spillover_fraction"] = round(float(fill_metrics["topk"][topk_key]["spillover_fraction"]), 6)
        total_utility += weighted_utility

    return round(total_utility, 6), components


def summarize_candidate(
    candidate_name: str,
    overrides: dict[str, Any],
    metrics: dict[str, Any],
    ranked_df: pd.DataFrame,
    topk_values: list[int],
    objective: dict[str, Any],
    reference_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    utility_total, utility_components = compute_policy_utility(metrics, ranked_df, topk_values, objective)
    fill_metrics = budget_fill_metrics(ranked_df, topk_values, int(objective.get("requested_budget", max(topk_values))))
    row: dict[str, Any] = {
        "candidate_name": candidate_name,
        "utility_total": utility_total,
        "overrides_json": json.dumps(overrides, sort_keys=True),
        "fill_rate": float(fill_metrics["fill_rate"]),
        "selected_for_budget_count": int(fill_metrics["selected_for_budget_count"]),
    }
    row.update(utility_components)
    for topk in topk_values:
        topk_key = str(topk)
        top_metrics = metrics["topk"][topk_key]
        row[f"top{topk}_hit_rate"] = float(top_metrics["topk_hit_rate"])
        row[f"top{topk}_high_risk_fraction"] = float(top_metrics["topk_high_risk_fraction"])
        row[f"top{topk}_cluster_count"] = int(top_metrics["topk_cluster_count"])
        row[f"top{topk}_mean_nearest_identity"] = float(top_metrics["topk_mean_nearest_identity"])
        row[f"top{topk}_spillover_fraction"] = float(fill_metrics["topk"][topk_key]["spillover_fraction"])
        row[f"top{topk}_selected_for_budget_n"] = int(fill_metrics["topk"][topk_key]["selected_for_budget_n"])
        for archetype in LEAKAGE_ARCHETYPES:
            row[f"top{topk}_{archetype}_fraction"] = archetype_fraction(ranked_df, topk, archetype)
    if reference_row is not None:
        for topk in topk_values:
            row[f"delta_top{topk}_hit_rate"] = row[f"top{topk}_hit_rate"] - float(reference_row[f"top{topk}_hit_rate"])
            row[f"delta_top{topk}_high_risk_fraction"] = row[f"top{topk}_high_risk_fraction"] - float(reference_row[f"top{topk}_high_risk_fraction"])
            row[f"delta_top{topk}_cluster_count"] = row[f"top{topk}_cluster_count"] - int(reference_row[f"top{topk}_cluster_count"])
            row[f"delta_top{topk}_mean_nearest_identity"] = row[f"top{topk}_mean_nearest_identity"] - float(reference_row[f"top{topk}_mean_nearest_identity"])
            row[f"delta_top{topk}_spillover_fraction"] = row[f"top{topk}_spillover_fraction"] - float(reference_row[f"top{topk}_spillover_fraction"])
        row["delta_fill_rate"] = row["fill_rate"] - float(reference_row["fill_rate"])
    return row


def build_summary_markdown(
    manifest_path: Path,
    output_dir: Path,
    baseline_row: dict[str, Any],
    best_row: dict[str, Any],
    top_rows: pd.DataFrame,
    best_overrides: dict[str, Any],
) -> str:
    def delta_value(row: dict[str, Any], key: str) -> float:
        value = row.get(key, 0.0)
        return float(value) if value is not None else 0.0

    lines = [
        f"# Policy Calibration Summary: {manifest_path.stem}",
        "",
        "## Outcome",
        f"- baseline candidate: `baseline` with utility `{baseline_row['utility_total']:.3f}`",
        f"- selected candidate: `{best_row['candidate_name']}` with utility `{best_row['utility_total']:.3f}`",
        f"- output directory: `{output_dir}`",
        "",
        "## Best-Config Deltas vs Baseline",
        "| Metric | Delta |",
        "|---|---:|",
        f"| Fill rate | {delta_value(best_row, 'delta_fill_rate'):.3f} |",
        f"| Top-12 hit rate | {delta_value(best_row, 'delta_top12_hit_rate'):.3f} |",
        f"| Top-12 high-risk fraction | {delta_value(best_row, 'delta_top12_high_risk_fraction'):.3f} |",
        f"| Top-12 spillover fraction | {delta_value(best_row, 'delta_top12_spillover_fraction'):.3f} |",
        f"| Top-12 cluster count | {int(delta_value(best_row, 'delta_top12_cluster_count'))} |",
        f"| Top-12 mean nearest identity | {delta_value(best_row, 'delta_top12_mean_nearest_identity'):.3f} |",
        f"| Top-24 hit rate | {delta_value(best_row, 'delta_top24_hit_rate'):.3f} |",
        f"| Top-24 high-risk fraction | {delta_value(best_row, 'delta_top24_high_risk_fraction'):.3f} |",
        f"| Top-24 spillover fraction | {delta_value(best_row, 'delta_top24_spillover_fraction'):.3f} |",
        f"| Top-24 cluster count | {int(delta_value(best_row, 'delta_top24_cluster_count'))} |",
        f"| Top-24 mean nearest identity | {delta_value(best_row, 'delta_top24_mean_nearest_identity'):.3f} |",
        "",
        "## Budget Use",
        "| Candidate | Fill rate | Selected-for-budget count | Top-12 spillover | Top-24 spillover |",
        "|---|---:|---:|---:|---:|",
        f"| baseline | {baseline_row['fill_rate']:.3f} | {int(baseline_row['selected_for_budget_count'])} | {baseline_row['top12_spillover_fraction']:.3f} | {baseline_row['top24_spillover_fraction']:.3f} |",
        f"| best | {best_row['fill_rate']:.3f} | {int(best_row['selected_for_budget_count'])} | {best_row['top12_spillover_fraction']:.3f} | {best_row['top24_spillover_fraction']:.3f} |",
        "",
        "## Leakage Shift vs Baseline",
        "| Metric | Baseline | Best |",
        "|---|---:|---:|",
        f"| Top-24 garbage fraction | {baseline_row['top24_garbage_fraction']:.3f} | {best_row['top24_garbage_fraction']:.3f} |",
        f"| Top-24 risky-high-activity fraction | {baseline_row['top24_risky_high_activity_fraction']:.3f} | {best_row['top24_risky_high_activity_fraction']:.3f} |",
        f"| Top-24 novel-weird fraction | {baseline_row['top24_novel_weird_fraction']:.3f} | {best_row['top24_novel_weird_fraction']:.3f} |",
        f"| Top-24 exact-known fraction | {baseline_row['top24_exact_known_fraction']:.3f} | {best_row['top24_exact_known_fraction']:.3f} |",
        "",
        "## Selected Overrides",
        "```yaml",
        yaml.safe_dump(best_overrides, sort_keys=False).strip(),
        "```",
        "",
        "## Leaderboard",
        "| Candidate | Utility | Fill rate | Top-12 hit | Top-12 risk | Top-24 hit | Top-24 risk | Top-24 spillover | Top-24 garbage | Top-24 risky | Top-24 novel-weird |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, row in top_rows.iterrows():
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["candidate_name"]),
                    f"{float(row['utility_total']):.3f}",
                    f"{float(row['fill_rate']):.3f}",
                    f"{float(row['top12_hit_rate']):.3f}",
                    f"{float(row['top12_high_risk_fraction']):.3f}",
                    f"{float(row['top24_hit_rate']):.3f}",
                    f"{float(row['top24_high_risk_fraction']):.3f}",
                    f"{float(row['top24_spillover_fraction']):.3f}",
                    f"{float(row['top24_garbage_fraction']):.3f}",
                    f"{float(row['top24_risky_high_activity_fraction']):.3f}",
                    f"{float(row['top24_novel_weird_fraction']):.3f}",
                ]
            )
            + " |"
        )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    manifest_path = resolve_path(args.manifest, REPO_ROOT, Path.cwd())
    if manifest_path is None:
        raise ValueError("Manifest path is required.")
    manifest = load_manifest(manifest_path)
    manifest_dir = manifest_path.parent

    config_path = resolve_path(manifest["pipeline"]["config_path"], REPO_ROOT, manifest_dir)
    dataset_path = resolve_path(manifest["dataset_csv"], REPO_ROOT, manifest_dir)
    reference_path = resolve_path(manifest.get("reference_csv"), REPO_ROOT, manifest_dir)
    output_dir_value = args.output if args.output else manifest["report"]["output_dir"]
    output_dir = resolve_output_dir(output_dir_value, REPO_ROOT)
    output_dir.mkdir(parents=True, exist_ok=True)

    base_config = load_config(config_path)
    base_config = apply_override_map(base_config, manifest.get("pipeline", {}).get("overrides", {}))
    dataset_df = pd.read_csv(dataset_path)
    evaluation_cfg = manifest["evaluation"]
    topk_values = [int(value) for value in evaluation_cfg["topk"]]
    positive_label_column = evaluation_cfg["positive_label_column"]
    high_risk_label_column = evaluation_cfg["high_risk_label_column"]
    tier_positive = evaluation_cfg["tier_positive"]
    objective = manifest["objective"]

    search_candidates = expand_search_space(manifest.get("search_space", {}))
    total_candidates = len(search_candidates)

    leaderboard_rows: list[dict[str, Any]] = []
    best_payload: dict[str, Any] | None = None

    with TemporaryDirectory() as tmp_dir:
        temp_root = Path(tmp_dir)
        baseline_master_df, baseline_config_path = run_pipeline_with_config(
            config=base_config,
            name="baseline",
            dataset_path=dataset_path,
            output_dir=temp_root,
            reference_path=reference_path,
            dataset_df=dataset_df,
        )
        baseline_ranked = mark_topk_flags(rank_full_triage(baseline_master_df), topk_values)
        baseline_metrics = evaluate_method(
            method_name="full_triage",
            ranked_df=baseline_ranked,
            full_master_df=baseline_master_df,
            topk_values=topk_values,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
            tier_positive=tier_positive,
        )
        baseline_row = summarize_candidate(
            candidate_name="baseline",
            overrides={},
            metrics=baseline_metrics,
            ranked_df=baseline_ranked,
            topk_values=topk_values,
            objective=objective,
            reference_row=None,
        )
        leaderboard_rows.append(baseline_row)
        best_payload = {
            "candidate_name": "baseline",
            "config": copy.deepcopy(base_config),
            "metrics": baseline_metrics,
            "ranked_df": baseline_ranked,
            "row": baseline_row,
            "resolved_config": baseline_config_path,
        }

        activity_only_ranked = mark_topk_flags(rank_activity_only(baseline_master_df), topk_values)
        activity_only_metrics = evaluate_method(
            method_name="activity_only",
            ranked_df=activity_only_ranked,
            full_master_df=baseline_master_df,
            topk_values=topk_values,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
            tier_positive=tier_positive,
        )

        for idx, override_map in enumerate(search_candidates, start=1):
            candidate_name = f"candidate_{idx:03d}"
            if idx == 1 or idx % 10 == 0 or idx == total_candidates:
                print(f"Evaluating {idx}/{total_candidates}: {candidate_name}")
            candidate_config = apply_override_map(base_config, override_map)
            candidate_master_df, _ = run_pipeline_with_config(
                config=candidate_config,
                name=candidate_name,
                dataset_path=dataset_path,
                output_dir=temp_root,
                reference_path=reference_path,
                dataset_df=dataset_df,
            )
            candidate_ranked = mark_topk_flags(rank_full_triage(candidate_master_df), topk_values)
            candidate_metrics = evaluate_method(
                method_name="full_triage",
                ranked_df=candidate_ranked,
                full_master_df=candidate_master_df,
                topk_values=topk_values,
                positive_label_column=positive_label_column,
                high_risk_label_column=high_risk_label_column,
                tier_positive=tier_positive,
            )
            candidate_row = summarize_candidate(
                candidate_name=candidate_name,
                overrides=override_map,
                metrics=candidate_metrics,
                ranked_df=candidate_ranked,
                topk_values=topk_values,
                objective=objective,
                reference_row=baseline_row,
            )
            leaderboard_rows.append(candidate_row)
            if candidate_row["utility_total"] > float(best_payload["row"]["utility_total"]):
                best_payload = {
                    "candidate_name": candidate_name,
                    "config": copy.deepcopy(candidate_config),
                    "metrics": candidate_metrics,
                    "ranked_df": candidate_ranked,
                    "row": candidate_row,
                    "resolved_config": None,
                    "overrides": override_map,
                }

    leaderboard = pd.DataFrame(leaderboard_rows).sort_values(
        ["utility_total", "fill_rate", "top24_hit_rate", "top24_high_risk_fraction"],
        ascending=[False, False, False, True],
    ).reset_index(drop=True)
    best_row = best_payload["row"]
    best_overrides = best_payload.get("overrides", {})

    used_manifest_path = output_dir / "used_manifest.yaml"
    leaderboard_path = output_dir / "leaderboard.csv"
    best_config_path = output_dir / "best_config.yaml"
    baseline_config_path = output_dir / "baseline_config.yaml"
    summary_path = output_dir / "summary.md"
    metrics_path = output_dir / "calibration_metrics.json"

    with TemporaryDirectory() as final_dir:
        final_root = Path(final_dir)
        baseline_master_df, _ = run_pipeline_with_config(
            config=base_config,
            name="baseline_persisted",
            dataset_path=dataset_path,
            output_dir=final_root,
            reference_path=reference_path,
            dataset_df=dataset_df,
        )
        best_master_df, _ = run_pipeline_with_config(
            config=best_payload["config"],
            name="best_persisted",
            dataset_path=dataset_path,
            output_dir=final_root,
            reference_path=reference_path,
            dataset_df=dataset_df,
        )
        shutil.copytree(final_root / "pipeline_baseline_persisted", output_dir / "pipeline_baseline", dirs_exist_ok=True)
        shutil.copytree(final_root / "pipeline_best_persisted", output_dir / "pipeline_best", dirs_exist_ok=True)

    leaderboard.to_csv(leaderboard_path, index=False)
    with best_config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(best_payload["config"], handle, sort_keys=False)
    with baseline_config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(base_config, handle, sort_keys=False)

    summary_text = build_summary_markdown(
        manifest_path=manifest_path,
        output_dir=output_dir,
        baseline_row=baseline_row,
        best_row=best_row,
        top_rows=leaderboard.head(10),
        best_overrides=best_overrides,
    )
    summary_path.write_text(summary_text, encoding="utf-8")
    shutil.copyfile(manifest_path, used_manifest_path)

    with metrics_path.open("w", encoding="utf-8") as handle:
        json.dump(
            to_builtin(
                {
                    "manifest": manifest,
                    "baseline": {
                        "row": baseline_row,
                        "metrics": baseline_metrics,
                    },
                    "activity_only": activity_only_metrics,
                    "best": {
                        "candidate_name": best_payload["candidate_name"],
                        "row": best_row,
                        "metrics": best_payload["metrics"],
                        "overrides": best_overrides,
                    },
                    "leaderboard_top10": leaderboard.head(10).to_dict(orient="records"),
                }
            ),
            handle,
            indent=2,
        )

    print(f"Calibration summary: {summary_path}")
    print(f"Leaderboard CSV: {leaderboard_path}")
    print(f"Best config: {best_config_path}")
    print(f"Calibration metrics JSON: {metrics_path}")


if __name__ == "__main__":
    main()
