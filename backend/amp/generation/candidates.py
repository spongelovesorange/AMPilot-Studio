from __future__ import annotations

from typing import Any

from amp.tools.sequence_utils import calculate_sequence_metrics


def _ensure_messages(state: dict[str, Any]) -> list[dict[str, Any]]:
    messages = state.get("messages")
    if not isinstance(messages, list):
        messages = []
        state["messages"] = messages
    return messages


def append_message(state: dict[str, Any], step: str, detail: Any) -> None:
    _ensure_messages(state).append({"step": step, "detail": detail})


def candidate_id_from_index(index: int) -> str:
    return f"AMP-{index + 1:03d}"


def normalize_candidates(raw: list[str]) -> list[str]:
    out = []
    for seq in raw:
        if not isinstance(seq, str):
            continue
        normalized = "".join([ch for ch in seq.upper().replace("-", "") if ch.isalpha()])
        if not normalized:
            continue
        if normalized in out:
            continue
        out.append(normalized)
    return out


def build_candidate_card(candidate: dict[str, Any], index: int) -> dict[str, Any]:
    seq = str(candidate.get("sequence", ""))
    metrics = calculate_sequence_metrics(seq)
    candidate.update({
        "candidate_id": candidate.get("candidate_id") or candidate_id_from_index(index),
        "sequence_canonical": metrics["sequence_canonical"],
    })
    return {
        "candidate_id": candidate["candidate_id"],
        "sequence": metrics["sequence_canonical"],
        "sequence_canonical": metrics["sequence_canonical"],
        "metrics": {
            "length": metrics["length"],
            "net_charge": metrics["net_charge"],
            "hydrophobicity": metrics["hydrophobicity"],
            "hydrophobic_moment": metrics["hydrophobic_moment"],
            "solubility_proxy": metrics["solubility_proxy"],
            "aggregation_proxy": metrics["aggregation_proxy"],
            "compositions": metrics["compositions"],
            "composition_signature": {
                "C": metrics["compositions"].get("C", 0),
                "P": metrics["compositions"].get("P", 0),
                "G": metrics["compositions"].get("G", 0),
            },
        },
        "source": candidate.get("source", "template"),
        "parent_template": candidate.get("parent_template"),
        "generation_rationale": candidate.get("generation_rationale", ""),
        "modifications": candidate.get("modifications", []),
        "constraint_tags": candidate.get("constraint_tags", []),
        "status": candidate.get("status", "generated"),
        "risk_flags": candidate.get("risk_flags", []),
    }
