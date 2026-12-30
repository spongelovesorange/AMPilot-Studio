from __future__ import annotations

import re
from collections import Counter
from typing import Any

from amp.tools.generation_conditions import utc_now_iso
from amp.tools.sequence_utils import (
    AminoAcidProperties,
    calculate_sequence_metrics,
    normalize_sequence,
)

from .candidates import append_message


_DEFAULT_MIN_LEN = 5
_DEFAULT_MAX_LEN = 60


def _coerce_int(value: Any, default: int | None = None) -> int | None:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return default


def _max_repeat_run(sequence: str) -> int:
    max_run = 0
    current = 0
    previous = ""
    for aa in sequence:
        if aa == previous:
            current += 1
        else:
            previous = aa
            current = 1
        max_run = max(max_run, current)
    return max_run


def _invalid_symbols(raw_sequence: str, normalized: str) -> list[str]:
    stripped = re.sub(r"[\s\-]", "", str(raw_sequence or "").upper())
    symbols = sorted({ch for ch in stripped if ch and (not ch.isalpha() or ch not in AminoAcidProperties)})
    missing_after_normalize = sorted({ch for ch in normalized if ch not in AminoAcidProperties})
    return sorted(set(symbols + missing_after_normalize))


def _filter_status(
    candidate: dict[str, Any],
    *,
    seen_sequences: set[str],
    min_len: int,
    max_len: int,
    generation_condition: dict[str, Any],
) -> dict[str, Any]:
    raw_sequence = str(candidate.get("sequence") or candidate.get("sequence_canonical") or "")
    sequence = normalize_sequence(raw_sequence)
    metrics = calculate_sequence_metrics(sequence)
    flags: list[str] = []

    invalid = _invalid_symbols(raw_sequence, sequence)
    if not sequence:
        flags.append("empty_or_malformed_sequence")
    if invalid:
        flags.append("invalid_amino_acid_symbol")
    if sequence in seen_sequences:
        flags.append("duplicate_sequence")
    if metrics.get("length", 0) < min_len or metrics.get("length", 0) > max_len:
        flags.append("length_outside_sanity_range")

    counts = Counter(sequence)
    length = max(int(metrics.get("length", 0) or 0), 1)
    if _max_repeat_run(sequence) >= 6 or (counts and max(counts.values()) / length >= 0.45):
        flags.append("excessive_repeated_residue")

    cys_bin = str(generation_condition.get("cys_bin") or "unknown")
    cys_count = int((metrics.get("compositions") or {}).get("C", 0) or 0)
    if cys_bin != "high" and cys_count > 2:
        flags.append("excessive_cysteine_for_condition")

    charge = float(metrics.get("net_charge", 0.0) or 0.0)
    if abs(charge) > 12 or abs(charge) / length > 0.55:
        flags.append("extreme_charge_proxy")

    hydrophobicity = float(metrics.get("hydrophobicity", 0.0) or 0.0)
    if hydrophobicity > 2.6 or hydrophobicity < -3.6:
        flags.append("extreme_hydrophobicity_proxy")

    aggregation = float(metrics.get("aggregation_proxy", 0.0) or 0.0)
    if aggregation >= 0.85:
        flags.append("obvious_aggregation_risk_proxy")

    passed = not flags
    return {
        "schema": "candidate_sanity_filter_v1",
        "node": "candidate_sanity_filter",
        "passed": passed,
        "status": "passed" if passed else "filtered",
        "flags": sorted(set(flags)),
        "invalid_symbols": invalid,
        "metrics": {
            "length": metrics.get("length"),
            "net_charge": metrics.get("net_charge"),
            "hydrophobicity": metrics.get("hydrophobicity"),
            "aggregation_proxy": metrics.get("aggregation_proxy"),
            "cys_count": cys_count,
        },
        "created_at": utc_now_iso(),
    }


def candidate_sanity_filter_node(state: dict[str, Any]) -> dict[str, Any]:
    candidates = list(state.get("candidate_sequences", []) or [])
    scenario = state.get("scenario", {}) or {}
    generation_condition = state.get("generation_condition", {}) or {}
    min_len = _coerce_int(scenario.get("min_length"), _DEFAULT_MIN_LEN) or _DEFAULT_MIN_LEN
    max_len = _coerce_int(scenario.get("max_length"), _DEFAULT_MAX_LEN) or _DEFAULT_MAX_LEN
    if max_len < min_len:
        max_len = _DEFAULT_MAX_LEN

    passed: list[dict[str, Any]] = []
    filtered: list[dict[str, Any]] = []
    seen_sequences: set[str] = set()
    flag_counts: Counter[str] = Counter()

    for candidate in candidates:
        candidate = dict(candidate)
        status = _filter_status(
            candidate,
            seen_sequences=seen_sequences,
            min_len=min_len,
            max_len=max_len,
            generation_condition=generation_condition,
        )
        sequence = normalize_sequence(candidate.get("sequence") or candidate.get("sequence_canonical") or "")
        candidate["filter_status"] = status
        if isinstance(candidate.get("provenance"), dict):
            candidate["provenance"] = dict(candidate["provenance"])
            candidate["provenance"]["filter_status"] = status
        if status["passed"]:
            passed.append(candidate)
            seen_sequences.add(sequence)
        else:
            candidate["status"] = "filtered"
            filtered.append(candidate)
        flag_counts.update(status.get("flags", []))

    summary = {
        "schema": "candidate_sanity_filter_summary_v1",
        "total": len(candidates),
        "passed": len(passed),
        "filtered": len(filtered),
        "min_length": min_len,
        "max_length": max_len,
        "flag_counts": dict(sorted(flag_counts.items())),
        "role": "sanity_gate_only_not_final_ranking",
        "created_at": utc_now_iso(),
    }
    state["candidate_sequences"] = passed
    state["filtered_candidates"] = filtered
    state["candidate_filter_summary"] = summary
    for batch in state.get("candidate_batches", []) or []:
        if not isinstance(batch, dict):
            continue
        batch.setdefault("generation_summary", {})["sanity_filter_summary"] = summary
        batch.setdefault("provenance", {})["sanity_filter_summary"] = summary

    append_message(
        state,
        "candidate_sanity_filter",
        {
            "passed": len(passed),
            "filtered": len(filtered),
            "flag_counts": summary["flag_counts"],
            "note": "Basic sanity gate only; AMP-Select, predictors, evidence review, and human review remain downstream.",
        },
    )
    return state
