from __future__ import annotations

from typing import Any

from .normalization import stable_hash


def modification_fingerprint(record_or_row: dict[str, Any]) -> str:
    mods = record_or_row.get("modifications") or []
    if not isinstance(mods, list):
        mods = [str(mods)]
    payload = {
        "modifications": sorted(str(item).strip().lower() for item in mods if str(item).strip()),
        "n_terminal_modification": str(record_or_row.get("n_terminal_modification") or "").strip().lower(),
        "c_terminal_modification": str(record_or_row.get("c_terminal_modification") or "").strip().lower(),
        "structure_type": str(record_or_row.get("structure_type") or "").strip().lower(),
        "annotated_display_sequence": str(record_or_row.get("annotated_display_sequence") or "").strip(),
    }
    return stable_hash(payload)[:16]


def internal_id_for_sequence(canonical_sequence: str, record_or_row: dict[str, Any] | None = None) -> str:
    record_or_row = record_or_row or {}
    canonical = str(canonical_sequence or "").strip().upper()
    mod_fp = modification_fingerprint(record_or_row)
    digest = stable_hash({"sequence": canonical, "modification_fingerprint": mod_fp})[:18]
    return f"AMPDB-{digest}"


def variant_group_id(canonical_sequence: str) -> str:
    canonical = str(canonical_sequence or "").strip().upper()
    return f"SEQGROUP-{stable_hash(canonical)[:16]}" if canonical else ""


def identity_fraction(query: str, subject: str) -> float:
    q = str(query or "").strip().upper()
    s = str(subject or "").strip().upper()
    if not q or not s:
        return 0.0
    matches = sum(1 for a, b in zip(q, s) if a == b)
    return matches / max(len(q), len(s))


def dedup_level(query: str, subject: str, *, same_modification: bool = False) -> str:
    identity = identity_fraction(query, subject)
    if query and query == subject and same_modification:
        return "exact_sequence_plus_modification_match"
    if query and query == subject:
        return "exact_sequence_match"
    if identity >= 0.9:
        return "clustered_identity_90"
    if identity >= 0.7:
        return "clustered_identity_70"
    if identity >= 0.4:
        return "near_sequence_match"
    return "unrelated"
