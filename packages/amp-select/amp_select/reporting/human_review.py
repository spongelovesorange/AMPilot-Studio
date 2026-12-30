from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


def _safe_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    if pd.isna(value) if not isinstance(value, (list, dict, tuple, set)) else False:
        return ""
    return value


def _row_value(row: pd.Series, column: str, default: Any = "") -> Any:
    if column not in row:
        return default
    value = _safe_value(row[column])
    return default if value == "" else value


def _candidate_card(row: pd.Series) -> dict[str, Any]:
    return {
        "candidate_id": str(_row_value(row, "seq_id")),
        "priority": str(_row_value(row, "recommended_priority")),
        "tier": str(_row_value(row, "tier")),
        "selection_status": str(_row_value(row, "selection_status")),
        "bucket": str(_row_value(row, "recommended_bucket")),
        "action": str(_row_value(row, "recommendation_action")),
        "confidence_band": str(_row_value(row, "confidence_band")),
        "reason_codes": str(_row_value(row, "decision_reason_codes")),
        "selection_reason_codes": str(_row_value(row, "selection_reason_codes")),
        "risk_flags": str(_row_value(row, "red_flag_codes")),
        "uncertainty_flags": str(_row_value(row, "uncertainty_flags")),
        "human_review_required": str(_row_value(row, "human_review_required")),
        "evidence_grade": str(_row_value(row, "evidence_grade")),
        "evidence_record_count": int(float(_row_value(row, "evidence_record_count", 0) or 0)),
        "evidence_conflict_count": int(float(_row_value(row, "evidence_conflict_count", 0) or 0)),
        "cluster_id": str(_row_value(row, "cluster_id")),
        "cluster_role": str(_row_value(row, "cluster_role")),
        "cluster_anchor_id": str(_row_value(row, "cluster_anchor_seq_id")),
        "replacement_if_removed": str(_row_value(row, "replacement_if_removed")),
        "review_note": str(_row_value(row, "decision_explanation")),
    }


def _backup_card(row: pd.Series) -> dict[str, Any]:
    return {
        "candidate_id": str(_row_value(row, "seq_id")),
        "backup_priority_rank": _row_value(row, "backup_priority_rank"),
        "tier": str(_row_value(row, "tier")),
        "confidence_band": str(_row_value(row, "confidence_band")),
        "cluster_id": str(_row_value(row, "cluster_id")),
        "why_not_selected": str(_row_value(row, "why_not_selected")),
        "promotion_trigger": str(_row_value(row, "promotion_trigger")),
        "not_selected_reason_codes": str(_row_value(row, "not_selected_reason_codes")),
        "evidence_grade": str(_row_value(row, "evidence_grade")),
        "human_review_required": str(_row_value(row, "human_review_required")),
    }


def build_human_review_packet(
    *,
    master_df: pd.DataFrame,
    cards_df: pd.DataFrame,
    backup_df: pd.DataFrame,
    batch_summary: dict[str, Any],
    evidence_eval: dict[str, Any],
    output_paths: dict[str, str | Path],
) -> dict[str, Any]:
    """Build an ID-only review packet for PI/wet-lab triage discussion."""

    selected_cards = [_candidate_card(row) for _, row in cards_df.iterrows()]
    backup_cards = [_backup_card(row) for _, row in backup_df.iterrows()]
    audit_artifacts = {key: str(Path(value).resolve()) for key, value in sorted(output_paths.items())}
    total_candidates = int(len(master_df))
    selected_count = int(len(cards_df))
    backup_count = int(len(backup_df))
    raw_sequence_columns = {
        "candidate_cards": "sequence" in cards_df.columns,
        "backup_candidates": "sequence" in backup_df.columns,
    }

    return {
        "schema_version": "1.0",
        "project": "Aegis-AMP / AMP-Select",
        "task_scope": "existing_candidate_pool_triage_only",
        "raw_sequence_exposed": any(raw_sequence_columns.values()),
        "raw_sequence_column_check": raw_sequence_columns,
        "pi_summary": {
            "total_candidates": total_candidates,
            "requested_budget": int(batch_summary.get("requested_budget", 0) or 0),
            "selected_count": selected_count,
            "backup_count": backup_count,
            "selected_cluster_count": int(batch_summary.get("selected_cluster_count", 0) or 0),
            "selection_strategy": str(batch_summary.get("selection_strategy", "")),
            "selection_mode": str(batch_summary.get("selection_mode", "")),
            "underfill": bool(batch_summary.get("underfill", False)),
            "underfill_note": str(batch_summary.get("underfill_note", "")),
            "top_selected_risk_codes": batch_summary.get("top_selected_risk_codes", []),
            "top_backup_blockers": batch_summary.get("top_backup_blockers", []),
        },
        "evidence_quality": evidence_eval,
        "review_gates": [
            "Confirm candidate IDs and provenance before downstream wet-lab planning.",
            "Review all candidates with red flags, evidence conflicts, or limited evidence grades.",
            "Use master audit table only when raw candidate records are required by an authorized reviewer.",
        ],
        "selected_candidates": selected_cards,
        "backup_candidates": backup_cards,
        "audit_artifacts": audit_artifacts,
    }


def _markdown_table(rows: list[dict[str, Any]], columns: list[tuple[str, str]], limit: int | None = None) -> list[str]:
    selected = rows[:limit] if limit is not None else rows
    lines = [
        "| " + " | ".join(title for title, _ in columns) + " |",
        "| " + " | ".join("---" for _ in columns) + " |",
    ]
    if not selected:
        lines.append("| " + " | ".join("" for _ in columns) + " |")
        return lines
    for row in selected:
        values = []
        for _, key in columns:
            value = str(row.get(key, "")).replace("\n", " ").replace("|", "/")
            values.append(value)
        lines.append("| " + " | ".join(values) + " |")
    return lines


def _packet_markdown(packet: dict[str, Any]) -> str:
    summary = packet["pi_summary"]
    evidence = packet["evidence_quality"]
    selected = packet["selected_candidates"]
    backups = packet["backup_candidates"]
    lines = [
        "# AMP-Select Human Review Packet",
        "",
        "## Scope",
        "",
        "- Existing candidate-pool triage only.",
        "- Candidate and backup tables are ID-only.",
        f"- Raw sequence exposed in this packet: {packet['raw_sequence_exposed']}.",
        "",
        "## Batch Summary",
        "",
        f"- Total candidates: {summary['total_candidates']}",
        f"- Requested budget: {summary['requested_budget']}",
        f"- Selected candidates: {summary['selected_count']}",
        f"- Backup candidates: {summary['backup_count']}",
        f"- Selected clusters: {summary['selected_cluster_count']}",
        f"- Strategy: {summary['selection_strategy']}",
        f"- Evidence citation coverage: {evidence.get('citation_coverage', 0.0)}",
        f"- Evidence conflict rate: {evidence.get('evidence_conflict_rate', 0.0)}",
        "",
        "## Selected Candidate IDs",
        "",
    ]
    lines.extend(
        _markdown_table(
            selected,
            [
                ("Priority", "priority"),
                ("Candidate ID", "candidate_id"),
                ("Bucket", "bucket"),
                ("Tier", "tier"),
                ("Evidence", "evidence_grade"),
                ("Review", "human_review_required"),
                ("Risk Flags", "risk_flags"),
            ],
        )
    )
    lines.extend(["", "## Backup Candidate IDs", ""])
    lines.extend(
        _markdown_table(
            backups,
            [
                ("Rank", "backup_priority_rank"),
                ("Candidate ID", "candidate_id"),
                ("Tier", "tier"),
                ("Evidence", "evidence_grade"),
                ("Why Not Selected", "why_not_selected"),
            ],
            limit=20,
        )
    )
    lines.extend(["", "## Review Gates", ""])
    lines.extend([f"- {gate}" for gate in packet.get("review_gates", [])])
    lines.extend(["", "## Audit Artifacts", ""])
    for key, value in packet.get("audit_artifacts", {}).items():
        lines.append(f"- `{key}`: `{value}`")
    return "\n".join(lines) + "\n"


def write_human_review_packet(
    *,
    output_dir: str | Path,
    master_df: pd.DataFrame,
    cards_df: pd.DataFrame,
    backup_df: pd.DataFrame,
    batch_summary: dict[str, Any],
    evidence_eval: dict[str, Any],
    output_paths: dict[str, str | Path],
) -> dict[str, Path]:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    packet = build_human_review_packet(
        master_df=master_df,
        cards_df=cards_df,
        backup_df=backup_df,
        batch_summary=batch_summary,
        evidence_eval=evidence_eval,
        output_paths=output_paths,
    )
    json_path = output_path / "human_review_packet.json"
    markdown_path = output_path / "human_review_packet.md"
    json_path.write_text(json.dumps(packet, indent=2, ensure_ascii=False), encoding="utf-8")
    markdown_path.write_text(_packet_markdown(packet), encoding="utf-8")
    return {
        "human_review_packet_json": json_path,
        "human_review_packet_md": markdown_path,
    }
