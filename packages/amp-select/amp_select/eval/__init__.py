from __future__ import annotations

__all__ = [
    "compute_portfolio_metrics",
    "evaluate_evidence_bundle",
    "leakage_summary",
    "run_replay_benchmark",
    "sequence_leakage_flags",
]


def __getattr__(name: str):
    if name == "compute_portfolio_metrics":
        from .portfolio_metrics import compute_portfolio_metrics

        return compute_portfolio_metrics
    if name == "evaluate_evidence_bundle":
        from .rag_eval import evaluate_evidence_bundle

        return evaluate_evidence_bundle
    if name in {"leakage_summary", "sequence_leakage_flags"}:
        from .leakage import leakage_summary, sequence_leakage_flags

        return {"leakage_summary": leakage_summary, "sequence_leakage_flags": sequence_leakage_flags}[name]
    if name == "run_replay_benchmark":
        from .replay_benchmark import run_replay_benchmark

        return run_replay_benchmark
    raise AttributeError(name)
