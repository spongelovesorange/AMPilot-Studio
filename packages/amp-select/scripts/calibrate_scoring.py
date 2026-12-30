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

from scripts.calibrate_policy import compute_policy_utility
from scripts.run_validation import (
    apply_override_map,
    evaluate_classification,
    evaluate_method,
    load_config,
    load_manifest,
    mark_topk_flags,
    rank_full_triage,
    resolve_output_dir,
    resolve_path,
    run_pipeline_with_config,
    to_builtin,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Calibrate AMP-Select scoring across multiple benchmarks.")
    parser.add_argument("--manifest", required=True, help="Path to a scoring calibration manifest YAML file.")
    parser.add_argument("--output", help="Override manifest report.output_dir.")
    return parser.parse_args()


def expand_search_space(search_space: dict[str, list[Any]]) -> list[dict[str, Any]]:
    keys = list(search_space.keys())
    if not keys:
        return [{}]
    values_product = itertools.product(*(search_space[key] for key in keys))
    return [dict(zip(keys, values)) for values in values_product]


def resolve_benchmark_paths(benchmark: dict[str, Any], manifest_dir: Path) -> tuple[Path, Path | None]:
    dataset_path = resolve_path(benchmark["dataset_csv"], REPO_ROOT, manifest_dir)
    reference_path = resolve_path(benchmark.get("reference_csv"), REPO_ROOT, manifest_dir)
    if dataset_path is None:
        raise ValueError(f"Benchmark {benchmark['name']} is missing dataset_csv.")
    return dataset_path, reference_path


def classification_utility(metrics: dict[str, Any], objective: dict[str, Any]) -> tuple[float, dict[str, float]]:
    coeffs = objective["coefficients"]
    topk_metrics = metrics.get("topk", {})
    top5_precision = float(topk_metrics.get("5", {}).get("topk_amp_precision", 0.0) or 0.0)
    top10_precision = float(topk_metrics.get("10", {}).get("topk_amp_precision", 0.0) or 0.0)
    tier_enrichment = float(metrics.get("tier_enrichment") or 0.0)
    tier_enrichment_capped = min(tier_enrichment, float(objective.get("tier_enrichment_cap", 2.0)))
    tier_enrichment_norm = tier_enrichment_capped / max(float(objective.get("tier_enrichment_cap", 2.0)), 1e-6)
    utility = (
        coeffs.get("auroc", 0.0) * float(metrics.get("auroc") or 0.0)
        + coeffs.get("auprc", 0.0) * float(metrics.get("auprc") or 0.0)
        + coeffs.get("top5_precision", 0.0) * top5_precision
        + coeffs.get("top10_precision", 0.0) * top10_precision
        + coeffs.get("tier_enrichment", 0.0) * tier_enrichment_norm
    )
    components = {
        "auroc": float(metrics.get("auroc") or 0.0),
        "auprc": float(metrics.get("auprc") or 0.0),
        "top5_precision": top5_precision,
        "top10_precision": top10_precision,
        "tier_enrichment_norm": tier_enrichment_norm,
    }
    return round(float(utility), 6), components


def evaluate_benchmark(
    benchmark: dict[str, Any],
    base_config: dict[str, Any],
    candidate_overrides: dict[str, Any],
    temp_root: Path,
    manifest_dir: Path,
) -> dict[str, Any]:
    dataset_path, reference_path = resolve_benchmark_paths(benchmark, manifest_dir)
    dataset_df = pd.read_csv(dataset_path)
    benchmark_config = apply_override_map(base_config, benchmark.get("pipeline_overrides", {}))
    benchmark_config = apply_override_map(benchmark_config, candidate_overrides)

    master_df, resolved_config_path = run_pipeline_with_config(
        config=benchmark_config,
        name=f"bench_{benchmark['name']}",
        dataset_path=dataset_path,
        output_dir=temp_root,
        reference_path=reference_path,
        dataset_df=dataset_df,
    )

    if benchmark["task_type"] == "classification":
        eval_cfg = benchmark["evaluation"]
        topk_values = [int(value) for value in eval_cfg["topk"]]
        metrics = evaluate_classification(
            scored_df=master_df,
            primary_score_field=eval_cfg["primary_score_field"],
            label_column=eval_cfg["positive_label_column"],
            tier_positive=eval_cfg["tier_positive"],
            topk_values=topk_values,
        )
        utility, utility_components = classification_utility(metrics, benchmark["objective"])
        return {
            "benchmark_name": benchmark["name"],
            "task_type": "classification",
            "metrics": metrics,
            "utility": utility,
            "utility_components": utility_components,
            "resolved_config": str(resolved_config_path),
        }

    eval_cfg = benchmark["evaluation"]
    topk_values = [int(value) for value in eval_cfg["topk"]]
    ranked_df = mark_topk_flags(rank_full_triage(master_df), topk_values)
    metrics = evaluate_method(
        method_name="full_triage",
        ranked_df=ranked_df,
        full_master_df=master_df,
        topk_values=topk_values,
        positive_label_column=eval_cfg["positive_label_column"],
        high_risk_label_column=eval_cfg["high_risk_label_column"],
        tier_positive=eval_cfg["tier_positive"],
    )
    utility, utility_components = compute_policy_utility(metrics, ranked_df, topk_values, benchmark["objective"])
    return {
        "benchmark_name": benchmark["name"],
        "task_type": "triage",
        "metrics": metrics,
        "utility": utility,
        "utility_components": utility_components,
        "resolved_config": str(resolved_config_path),
    }


def candidate_rows(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [{"name": "baseline", "overrides": {}}]
    for idx, candidate in enumerate(manifest.get("candidates", []), start=1):
        rows.append(
            {
                "name": str(candidate.get("name") or f"candidate_{idx:03d}"),
                "overrides": candidate.get("overrides", {}),
            }
        )
    for idx, overrides in enumerate(expand_search_space(manifest.get("search_space", {})), start=1):
        rows.append(
            {
                "name": f"search_{idx:03d}",
                "overrides": overrides,
            }
        )
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        key = json.dumps(row["overrides"], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    return deduped


def summarize_candidate(
    candidate_name: str,
    overrides: dict[str, Any],
    benchmark_results: list[dict[str, Any]],
    benchmark_weights: dict[str, float],
) -> dict[str, Any]:
    total_utility = 0.0
    row: dict[str, Any] = {
        "candidate_name": candidate_name,
        "overrides_json": json.dumps(overrides, sort_keys=True),
    }
    for result in benchmark_results:
        name = result["benchmark_name"]
        weight = float(benchmark_weights.get(name, 1.0))
        utility = float(result["utility"])
        total_utility += weight * utility
        row[f"{name}_utility"] = utility
        if result["task_type"] == "classification":
            metrics = result["metrics"]
            row[f"{name}_auroc"] = float(metrics.get("auroc") or 0.0)
            row[f"{name}_auprc"] = float(metrics.get("auprc") or 0.0)
            row[f"{name}_top5_precision"] = float(metrics["topk"].get("5", {}).get("topk_amp_precision") or 0.0)
            row[f"{name}_top10_precision"] = float(metrics["topk"].get("10", {}).get("topk_amp_precision") or 0.0)
        else:
            metrics = result["metrics"]
            row[f"{name}_top12_hit_rate"] = float(metrics["topk"]["12"]["topk_hit_rate"] or 0.0)
            row[f"{name}_top12_high_risk_fraction"] = float(metrics["topk"]["12"]["topk_high_risk_fraction"] or 0.0)
            row[f"{name}_top24_hit_rate"] = float(metrics["topk"]["24"]["topk_hit_rate"] or 0.0)
            row[f"{name}_top24_high_risk_fraction"] = float(metrics["topk"]["24"]["topk_high_risk_fraction"] or 0.0)
            row[f"{name}_top24_mean_nearest_identity"] = float(metrics["topk"]["24"]["topk_mean_nearest_identity"] or 0.0)
    row["utility_total"] = round(total_utility, 6)
    return row


def build_summary_markdown(
    manifest_path: Path,
    output_dir: Path,
    benchmark_weights: dict[str, float],
    best_row: dict[str, Any],
    leaderboard: pd.DataFrame,
) -> str:
    lines = [
        f"# Multi-Benchmark Scoring Calibration: {manifest_path.stem}",
        "",
        "## Outcome",
        f"- selected candidate: `{best_row['candidate_name']}` with aggregate utility `{float(best_row['utility_total']):.3f}`",
        f"- output directory: `{output_dir}`",
        "",
        "## Benchmark Weights",
    ]
    for name, weight in benchmark_weights.items():
        lines.append(f"- `{name}`: `{weight:.2f}`")
    lines.extend(
        [
            "",
            "## Best Candidate Metrics",
            f"- `amp_vs_nonamp` AUROC: `{float(best_row.get('amp_vs_nonamp_auroc', 0.0)):.3f}`",
            f"- `amp_vs_nonamp` AUPRC: `{float(best_row.get('amp_vs_nonamp_auprc', 0.0)):.3f}`",
            f"- `system_level_v2` Top-12 hit / risk: `{float(best_row.get('system_level_v2_top12_hit_rate', 0.0)):.3f}` / `{float(best_row.get('system_level_v2_top12_high_risk_fraction', 0.0)):.3f}`",
            f"- `system_level_real_val` Top-24 hit / risk / nearest identity: `{float(best_row.get('system_level_real_val_top24_hit_rate', 0.0)):.3f}` / `{float(best_row.get('system_level_real_val_top24_high_risk_fraction', 0.0)):.3f}` / `{float(best_row.get('system_level_real_val_top24_mean_nearest_identity', 0.0)):.3f}`",
            "",
            "## Leaderboard",
            "| Candidate | Utility | AMP AUROC | AMP AUPRC | v2 Top-12 hit | v2 Top-12 risk | real-val Top-24 hit | real-val Top-24 risk | real-val Top-24 nearest id |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for _, row in leaderboard.head(10).iterrows():
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["candidate_name"]),
                    f"{float(row['utility_total']):.3f}",
                    f"{float(row.get('amp_vs_nonamp_auroc', 0.0)):.3f}",
                    f"{float(row.get('amp_vs_nonamp_auprc', 0.0)):.3f}",
                    f"{float(row.get('system_level_v2_top12_hit_rate', 0.0)):.3f}",
                    f"{float(row.get('system_level_v2_top12_high_risk_fraction', 0.0)):.3f}",
                    f"{float(row.get('system_level_real_val_top24_hit_rate', 0.0)):.3f}",
                    f"{float(row.get('system_level_real_val_top24_high_risk_fraction', 0.0)):.3f}",
                    f"{float(row.get('system_level_real_val_top24_mean_nearest_identity', 0.0)):.3f}",
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    manifest_path = resolve_path(args.manifest, REPO_ROOT, Path.cwd())
    if manifest_path is None:
        raise ValueError("Manifest path is required.")
    manifest = load_manifest(manifest_path)
    manifest_dir = manifest_path.parent

    output_dir_value = args.output if args.output else manifest["report"]["output_dir"]
    output_dir = resolve_output_dir(output_dir_value, REPO_ROOT)
    output_dir.mkdir(parents=True, exist_ok=True)

    config_path = resolve_path(manifest["config_path"], REPO_ROOT, manifest_dir)
    base_config = load_config(config_path)

    candidates = candidate_rows(manifest)
    benchmark_weights = {bench["name"]: float(bench.get("weight", 1.0)) for bench in manifest["benchmarks"]}

    leaderboard_rows: list[dict[str, Any]] = []
    best_payload: dict[str, Any] | None = None

    with TemporaryDirectory() as tmp_dir:
        temp_root = Path(tmp_dir)
        for idx, candidate in enumerate(candidates, start=1):
            print(f"Evaluating {idx}/{len(candidates)}: {candidate['name']}")
            benchmark_results: list[dict[str, Any]] = []
            candidate_config = apply_override_map(base_config, candidate["overrides"])
            for benchmark in manifest["benchmarks"]:
                benchmark_results.append(
                    evaluate_benchmark(
                        benchmark=benchmark,
                        base_config=candidate_config,
                        candidate_overrides={},
                        temp_root=temp_root,
                        manifest_dir=manifest_dir,
                    )
                )
            row = summarize_candidate(candidate["name"], candidate["overrides"], benchmark_results, benchmark_weights)
            leaderboard_rows.append(row)
            if best_payload is None or float(row["utility_total"]) > float(best_payload["row"]["utility_total"]):
                best_payload = {
                    "candidate_name": candidate["name"],
                    "config": copy.deepcopy(candidate_config),
                    "row": row,
                    "benchmark_results": benchmark_results,
                    "overrides": candidate["overrides"],
                }

    leaderboard = pd.DataFrame(leaderboard_rows).sort_values(
        ["utility_total", "system_level_real_val_top24_hit_rate", "system_level_real_val_top24_high_risk_fraction"],
        ascending=[False, False, True],
    ).reset_index(drop=True)

    best_config_path = output_dir / "best_config.yaml"
    leaderboard_path = output_dir / "leaderboard.csv"
    summary_path = output_dir / "summary.md"
    metrics_path = output_dir / "scoring_calibration_metrics.json"
    used_manifest_path = output_dir / "used_manifest.yaml"

    leaderboard.to_csv(leaderboard_path, index=False)
    with best_config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(best_payload["config"], handle, sort_keys=False)
    summary_text = build_summary_markdown(
        manifest_path=manifest_path,
        output_dir=output_dir,
        benchmark_weights=benchmark_weights,
        best_row=best_payload["row"],
        leaderboard=leaderboard,
    )
    summary_path.write_text(summary_text, encoding="utf-8")
    shutil.copyfile(manifest_path, used_manifest_path)
    with metrics_path.open("w", encoding="utf-8") as handle:
        json.dump(
            to_builtin(
                {
                    "manifest": manifest,
                    "best": {
                        "candidate_name": best_payload["candidate_name"],
                        "row": best_payload["row"],
                        "overrides": best_payload["overrides"],
                        "benchmark_results": best_payload["benchmark_results"],
                    },
                    "leaderboard_top10": leaderboard.head(10).to_dict(orient="records"),
                }
            ),
            handle,
            indent=2,
        )

    print(f"Scoring calibration summary: {summary_path}")
    print(f"Leaderboard CSV: {leaderboard_path}")
    print(f"Best config: {best_config_path}")
    print(f"Scoring calibration metrics JSON: {metrics_path}")


if __name__ == "__main__":
    main()
