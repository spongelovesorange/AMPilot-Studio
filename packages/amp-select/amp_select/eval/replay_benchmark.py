from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pandas as pd

from amp_select.eval.leakage import leakage_summary, sequence_leakage_flags
from amp_select.eval.portfolio_metrics import compute_portfolio_metrics
from amp_select.eval.rag_eval import evaluate_evidence_bundle
from amp_select.pipeline import parse_reference_library, run_pipeline


def _eligible_for_baseline(master_df: pd.DataFrame) -> pd.Series:
    pass_filter = master_df.get("pass_fast_filter", pd.Series(0, index=master_df.index)).fillna(0).astype(int) == 1
    tier_ok = master_df.get("tier", pd.Series("", index=master_df.index)).astype(str).isin({"Tier 1", "Tier 2"})
    return pass_filter & tier_ok


def _baseline_frame(master_df: pd.DataFrame, selected_ids: list[str]) -> pd.DataFrame:
    selected_set = set(selected_ids)
    frame = master_df.copy()
    frame["selected_for_budget"] = frame["seq_id"].astype(str).isin(selected_set).astype(int)
    frame["selection_status"] = frame["seq_id"].astype(str).map(lambda seq_id: "Selected" if seq_id in selected_set else "Backup")
    return frame


def _ranked_baseline(
    master_df: pd.DataFrame,
    *,
    name: str,
    budget: int,
    sort_columns: list[str],
    ascending: list[bool],
    seed: int,
    positive_label_column: str | None = None,
    high_risk_label_column: str | None = None,
) -> dict[str, Any]:
    eligible = master_df.loc[_eligible_for_baseline(master_df)].copy()
    if name == "random_eligible_topk":
        rng = random.Random(seed)
        ordered_ids = eligible["seq_id"].astype(str).tolist()
        rng.shuffle(ordered_ids)
        selected_ids = ordered_ids[:budget]
    else:
        selected_ids = (
            eligible.sort_values(sort_columns, ascending=ascending)
            .head(budget)["seq_id"]
            .astype(str)
            .tolist()
        )
    metrics = compute_portfolio_metrics(
        _baseline_frame(master_df, selected_ids),
        positive_label_column=positive_label_column,
        high_risk_label_column=high_risk_label_column,
    )
    return {
        "name": name,
        "selected_candidate_ids": selected_ids,
        "metrics": metrics,
    }


def _write_replay_summary(path: Path, payload: dict[str, Any]) -> None:
    lines = [
        "# AMP-Select Replay Benchmark",
        "",
        "## Scope",
        "",
        "- Existing candidate-pool replay only.",
        "- Benchmark outputs list candidate IDs only.",
        "- No candidate strings, edits, or design suggestions are emitted.",
        "",
        "## Main Run",
        "",
    ]
    main_metrics = payload.get("amp_select_metrics", {})
    for key in (
        "requested_budget",
        "selected_count",
        "fill_rate",
        "selected_cluster_count",
        "selected_high_risk_flag_fraction",
        "selected_human_review_fraction",
        "selected_near_duplicate_fraction",
    ):
        if key in main_metrics:
            lines.append(f"- {key}: {main_metrics[key]}")
    lines.extend(["", "## Baselines", ""])
    for baseline in payload.get("baselines", []):
        metrics = baseline.get("metrics", {})
        lines.append(f"### {baseline.get('name', 'baseline')}")
        lines.append("")
        lines.append(f"- selected_count: {metrics.get('selected_count', 0)}")
        lines.append(f"- selected_cluster_count: {metrics.get('selected_cluster_count', 0)}")
        lines.append(f"- selected_high_risk_flag_fraction: {metrics.get('selected_high_risk_flag_fraction', 0.0)}")
        lines.append(f"- selected_near_duplicate_fraction: {metrics.get('selected_near_duplicate_fraction', 0.0)}")
        lines.append("")
    lines.extend(["## Leakage Summary", ""])
    for key, value in payload.get("leakage_summary", {}).items():
        lines.append(f"- {key}: {value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_replay_benchmark(
    *,
    input_path: str | Path,
    output_dir: str | Path,
    config_path: str | Path | None = None,
    reference_path: str | Path | None = None,
    budget: int | None = None,
    strategy: str | None = None,
    positive_label_column: str | None = None,
    high_risk_label_column: str | None = None,
    seed: int = 13,
) -> dict[str, Path]:
    """Run the pipeline plus ID-only portfolio baselines for retrospective replay."""

    root = Path(output_dir)
    pipeline_dir = root / "pipeline"
    root.mkdir(parents=True, exist_ok=True)

    pipeline_outputs = run_pipeline(
        input_path=input_path,
        output_dir=pipeline_dir,
        config_path=config_path,
        reference_path=reference_path,
        selection_budget_override=budget,
        selection_strategy_override=strategy,
    )
    master_df = pd.read_csv(pipeline_outputs["master_table"])
    input_df = pd.read_csv(input_path)
    for label_column in (positive_label_column, high_risk_label_column):
        if label_column and label_column in input_df.columns and label_column not in master_df.columns:
            label_map = input_df.assign(seq_id=input_df["seq_id"].astype(str)).set_index("seq_id")[label_column].to_dict()
            master_df[label_column] = master_df["seq_id"].astype(str).map(label_map)
    requested_budget = int(master_df["selection_budget"].dropna().iloc[0]) if not master_df.empty else int(budget or 0)
    amp_select_metrics = compute_portfolio_metrics(
        master_df,
        positive_label_column=positive_label_column,
        high_risk_label_column=high_risk_label_column,
    )
    baselines = [
        _ranked_baseline(
            master_df,
            name="score_only_topk",
            budget=requested_budget,
            sort_columns=["total_score", "activity_score", "safety_score"],
            ascending=[False, False, False],
            seed=seed,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
        ),
        _ranked_baseline(
            master_df,
            name="activity_only_topk",
            budget=requested_budget,
            sort_columns=["activity_score", "total_score"],
            ascending=[False, False],
            seed=seed,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
        ),
        _ranked_baseline(
            master_df,
            name="random_eligible_topk",
            budget=requested_budget,
            sort_columns=["total_score"],
            ascending=[False],
            seed=seed,
            positive_label_column=positive_label_column,
            high_risk_label_column=high_risk_label_column,
        ),
    ]

    reference_df = parse_reference_library(reference_path)
    leakage_frame = sequence_leakage_flags(input_df, reference_df if reference_path else None)
    evidence_eval = evaluate_evidence_bundle(
        pipeline_outputs["evidence_bundle"],
        expected_candidate_ids=master_df["seq_id"].astype(str).tolist(),
    )
    selected_ids = master_df.loc[master_df["selected_for_budget"].fillna(0).astype(int) == 1, "seq_id"].astype(str).tolist()

    payload = {
        "schema_version": "1.0",
        "task_scope": "existing_candidate_pool_triage_only",
        "raw_sequence_exposed": False,
        "pipeline_outputs": {key: str(value) for key, value in pipeline_outputs.items()},
        "selected_candidate_ids": selected_ids,
        "amp_select_metrics": amp_select_metrics,
        "baselines": baselines,
        "leakage_summary": leakage_summary(leakage_frame),
        "evidence_eval": evidence_eval,
        "notes": [
            "Replay metrics are decision-support diagnostics, not potency claims.",
            "Baseline comparisons are ID-only and do not emit candidate strings.",
        ],
    }

    metrics_path = root / "replay_metrics.json"
    summary_path = root / "replay_summary.md"
    metrics_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_replay_summary(summary_path, payload)
    return {
        "pipeline_output_dir": pipeline_dir,
        "replay_metrics": metrics_path,
        "replay_summary": summary_path,
    }
