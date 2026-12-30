#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from amp_select.eval.replay_benchmark import run_replay_benchmark


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run AMP-Select ID-only replay benchmark.")
    parser.add_argument("--input", required=True, help="Input CSV with existing candidate records.")
    parser.add_argument("--output-dir", required=True, help="Directory for replay outputs.")
    parser.add_argument("--config", help="Optional scoring config YAML.")
    parser.add_argument("--reference", help="Optional reference CSV.")
    parser.add_argument("--budget", type=int, help="Optional budget override.")
    parser.add_argument(
        "--strategy",
        choices=["strict", "conservative", "balanced", "explore", "exploratory"],
        help="Optional selection strategy override.",
    )
    parser.add_argument("--positive-label-column", help="Optional retrospective useful-hit label column.")
    parser.add_argument("--high-risk-label-column", help="Optional retrospective high-risk label column.")
    parser.add_argument("--seed", type=int, default=13, help="Random baseline seed.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    outputs = run_replay_benchmark(
        input_path=Path(args.input),
        output_dir=Path(args.output_dir),
        config_path=Path(args.config) if args.config else None,
        reference_path=Path(args.reference) if args.reference else None,
        budget=args.budget,
        strategy=args.strategy,
        positive_label_column=args.positive_label_column,
        high_risk_label_column=args.high_risk_label_column,
        seed=args.seed,
    )
    print(f"Pipeline output dir: {outputs['pipeline_output_dir']}")
    print(f"Replay metrics: {outputs['replay_metrics']}")
    print(f"Replay summary: {outputs['replay_summary']}")


if __name__ == "__main__":
    main()
