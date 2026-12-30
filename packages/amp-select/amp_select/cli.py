from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from .eval.replay_benchmark import run_replay_benchmark
from .pipeline import load_config, parse_reference_library, run_pipeline
from .schema import SchemaValidationError, validate_input_table


def _add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--input", required=True, help="Input CSV with seq_id and sequence columns.")
    parser.add_argument("--output-dir", required=True, help="Directory for pipeline outputs.")
    parser.add_argument("--config", help="Optional YAML config override.")
    parser.add_argument("--reference", help="Optional reference CSV with sequence,label,source columns.")
    parser.add_argument(
        "--budget",
        type=int,
        help="Optional candidate budget override for wet-lab selection, e.g. 12 or 24.",
    )
    parser.add_argument(
        "--strategy",
        choices=["strict", "conservative", "balanced", "explore", "exploratory"],
        help="Optional selection strategy override for candidate allocation.",
    )


def _add_validate_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--input", required=True, help="Input CSV with seq_id and sequence columns.")
    parser.add_argument("--config", help="Optional YAML config override.")
    parser.add_argument("--reference", help="Optional reference CSV with sequence,label,source columns.")


def _add_benchmark_arguments(parser: argparse.ArgumentParser) -> None:
    _add_run_arguments(parser)
    parser.add_argument("--positive-label-column", help="Optional retrospective useful-hit label column.")
    parser.add_argument("--high-risk-label-column", help="Optional retrospective high-risk label column.")
    parser.add_argument("--seed", type=int, default=13, help="Random baseline seed.")




def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AMP-Select candidate triage CLI")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True

    run_parser = subparsers.add_parser("run", help="Run the AMP-Select triage pipeline.")
    _add_run_arguments(run_parser)

    validate_parser = subparsers.add_parser("validate", help="Validate config and CSV inputs without scoring.")
    _add_validate_arguments(validate_parser)

    benchmark_parser = subparsers.add_parser("benchmark", help="Run ID-only replay benchmark and baselines.")
    _add_benchmark_arguments(benchmark_parser)


    return parser


def build_legacy_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AMP-Select candidate triage CLI")
    _add_run_arguments(parser)
    parser.set_defaults(command="run")
    return parser


def _validate_inputs(args: argparse.Namespace) -> None:
    load_config(Path(args.config) if args.config else None)
    input_df = pd.read_csv(args.input)
    validate_input_table(input_df, args.input)
    if args.reference:
        parse_reference_library(Path(args.reference))


def _run(args: argparse.Namespace) -> None:
    outputs = run_pipeline(
        input_path=Path(args.input),
        output_dir=Path(args.output_dir),
        config_path=Path(args.config) if args.config else None,
        reference_path=Path(args.reference) if args.reference else None,
        selection_budget_override=args.budget,
        selection_strategy_override=args.strategy,
    )
    print(f"Master table: {outputs['master_table']}")
    print(f"Candidate cards: {outputs['candidate_cards']}")
    print(f"Cluster summary: {outputs['cluster_summary']}")
    print(f"Backup candidates: {outputs['backup_candidates']}")
    print(f"Batch summary: {outputs['batch_summary']}")
    print(f"Evidence bundle: {outputs['evidence_bundle']}")
    print(f"Human review packet: {outputs['human_review_packet_md']}")
    print(f"Run manifest: {outputs['run_manifest']}")


def _benchmark(args: argparse.Namespace) -> None:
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






def main(argv: list[str] | None = None) -> None:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    parser_commands = {"run", "validate", "benchmark", "-h", "--help"}
    if raw_args and raw_args[0] not in parser_commands:
        parser = build_legacy_parser()
    else:
        parser = build_parser()

    args = parser.parse_args(raw_args)
    if not getattr(args, "command", None):
        parser.print_help()
        return

    try:
        if args.command == "validate":
            _validate_inputs(args)
            print("Validation OK")
            return
        if args.command == "run":
            _run(args)
            return
        if args.command == "benchmark":
            _benchmark(args)
            return
        parser.error(f"Unknown command: {args.command}")
    except SchemaValidationError as exc:
        print(f"Validation error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
