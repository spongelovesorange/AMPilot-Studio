from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from amp.tools.sequence_utils import calculate_sequence_metrics

STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")


def stable_hash(value: Any, prefix: str = "") -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True) if not isinstance(value, str) else value
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"{prefix}{digest}" if prefix else digest


def normalize_sequence(sequence: str) -> dict[str, Any]:
    display = str(sequence or "").strip()
    upper = display.upper()
    compact = re.sub(r"\s+", "", upper)
    alpha_only = re.sub(r"[^A-Z]", "", compact)
    unusual = sorted(set(alpha_only) - STANDARD_AA)
    canonical = "".join(aa for aa in alpha_only if aa in STANDARD_AA)
    flags: list[str] = []
    if display != compact:
        flags.append("sequence_whitespace_removed")
    if unusual:
        flags.append("unusual_residues_present")
    if re.search(r"[^A-Za-z\s]", display):
        flags.append("modified_or_annotated_display_sequence")
    if canonical != alpha_only:
        flags.append("canonical_sequence_drops_unusual_residues")
    return {
        "display_sequence": display,
        "normalized_sequence": alpha_only,
        "canonical_sequence": canonical,
        "unusual_residues": unusual,
        "curation_flags": flags,
        "valid_standard_sequence": bool(canonical) and not unusual,
        "sequence_hash": stable_hash(canonical, prefix="sha256:") if canonical else "",
    }


def infer_peptide_type(row: dict[str, Any]) -> str:
    text = " ".join(str(row.get(key) or "") for key in ("name", "claim", "activity", "source", "source_database")).lower()
    if "patent" in text:
        return "patent"
    if "clinical" in text:
        return "clinical"
    if "synthetic" in text:
        return "synthetic"
    if "predicted" in text:
        return "predicted"
    if any(token in text for token in ("natural", "frog", "plant", "insect", "human", "animal")):
        return "natural"
    return "unknown"


def infer_structure_type(modifications: list[str], sequence_info: dict[str, Any], row: dict[str, Any]) -> str:
    text = " ".join(str(x) for x in modifications + [row.get("claim", ""), row.get("toxicity", ""), row.get("activity", "")]).lower()
    if "cyclic" in text:
        return "cyclic"
    if "stapled" in text:
        return "stapled"
    if "disulfide" in text or sequence_info["canonical_sequence"].count("C") >= 4:
        return "disulfide"
    if modifications or sequence_info.get("unusual_residues"):
        return "modified"
    return "linear"


def computed_features(sequence: str) -> dict[str, Any]:
    if not sequence:
        return {}
    metrics = calculate_sequence_metrics(sequence)
    counts = metrics.get("compositions", {}) or {}
    length = max(int(metrics.get("length") or 0), 1)
    return {
        **metrics,
        "KR_fraction": round((int(counts.get("K") or 0) + int(counts.get("R") or 0)) / length, 4),
        "Cys_count": int(counts.get("C") or 0),
        "aromatic_fraction": metrics.get("aromatic_ratio", 0.0),
    }


def parse_listish(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, dict):
        return [str(v).strip() for v in value.values() if str(v).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    chunks = re.split(r"[;|#]+|##", text)
    return [chunk.strip() for chunk in chunks if chunk.strip()]

