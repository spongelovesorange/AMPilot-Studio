from __future__ import annotations

from typing import Any

import pandas as pd

from amp_select.pipeline import normalized_identity, normalize_sequence


def sequence_leakage_flags(
    candidates: pd.DataFrame,
    references: pd.DataFrame | None = None,
    *,
    exact_threshold: float = 1.0,
    near_duplicate_threshold: float = 0.9,
    cluster_column: str = "cluster_id",
    source_column: str = "source",
) -> pd.DataFrame:
    """Add leakage-oriented flags without printing or returning raw strings beyond the input frame."""

    annotated = candidates.copy()
    annotated["_normalized_candidate"] = annotated["sequence"].map(normalize_sequence) if "sequence" in annotated.columns else ""

    reference_sequences: list[str] = []
    if references is not None and not references.empty and "sequence" in references.columns:
        reference_sequences = references["sequence"].map(normalize_sequence).dropna().astype(str).tolist()

    max_ref_identity: list[float] = []
    for sequence in annotated["_normalized_candidate"].astype(str):
        if not sequence or not reference_sequences:
            max_ref_identity.append(0.0)
            continue
        max_ref_identity.append(max(normalized_identity(sequence, ref) for ref in reference_sequences))

    annotated["leakage_max_reference_identity"] = [round(value, 4) for value in max_ref_identity]
    annotated["leakage_exact_reference_match"] = (
        annotated["leakage_max_reference_identity"] >= exact_threshold
    ).astype(int)
    annotated["leakage_near_duplicate_reference_match"] = (
        annotated["leakage_max_reference_identity"] >= near_duplicate_threshold
    ).astype(int)
    annotated["leakage_cluster_key"] = annotated[cluster_column].astype(str) if cluster_column in annotated.columns else ""
    annotated["leakage_source_key"] = annotated[source_column].astype(str) if source_column in annotated.columns else ""
    return annotated.drop(columns=["_normalized_candidate"], errors="ignore")


def leakage_summary(frame: pd.DataFrame) -> dict[str, Any]:
    total = max(int(len(frame)), 1)
    return {
        "rows": int(len(frame)),
        "exact_reference_fraction": round(float(frame.get("leakage_exact_reference_match", pd.Series(dtype=float)).mean() or 0.0), 4),
        "near_duplicate_reference_fraction": round(float(frame.get("leakage_near_duplicate_reference_match", pd.Series(dtype=float)).mean() or 0.0), 4),
        "cluster_count": int(frame["leakage_cluster_key"].nunique()) if "leakage_cluster_key" in frame.columns else 0,
        "source_count": int(frame["leakage_source_key"].nunique()) if "leakage_source_key" in frame.columns else 0,
        "cluster_max_fraction": round(
            float(frame["leakage_cluster_key"].value_counts().max() / total)
            if "leakage_cluster_key" in frame.columns and len(frame) > 0
            else 0.0,
            4,
        ),
    }
