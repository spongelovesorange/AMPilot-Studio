"""Merge retrieved source records without replacing passages already reviewed."""
from __future__ import annotations

import copy
import json


def _unique(values):
    result, seen = [], set()
    for value in values:
        key = json.dumps(value, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            result.append(copy.deepcopy(value))
            seen.add(key)
    return result


def _metadata(old, new):
    result = copy.deepcopy(old)
    for key, value in new.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _metadata(result[key], value)
        elif isinstance(value, list) and isinstance(result.get(key), list):
            result[key] = _unique(result[key] + value)
        elif value not in (None, "", [], {}) or key not in result:
            result[key] = copy.deepcopy(value)
    return result


def _passages(reading):
    return [p for p in reading.get("passages", [])
            if isinstance(p, dict) and str(p.get("text") or "").strip()]


def _readings(source):
    record = source.get("record") or {}
    readings = [r for r in record.get("focused_readings", [])
                if isinstance(r, dict) and _passages(r)]
    latest = record.get("focused_reading") or {}
    if _passages(latest) and latest.get("passage_scope") != "union_of_saved_focused_readings":
        readings.append(latest)
    return readings


def _legacy_excerpts(source):
    record = source.get("record") or {}
    excerpts = list(record.get("full_text_excerpt_history") or [])
    # Older saved sources can have genuine excerpt text without structured
    # passages. Preserve that text; an empty coverage flag is not evidence.
    if (source.get("coverage") == "full_text_excerpts"
            and str(source.get("excerpt") or "").strip()
            and not _readings(source) and not excerpts):
        excerpts.append({key: copy.deepcopy(source[key]) for key in
                         ("excerpt", "limitation", "retrieved_at") if key in source})
    return excerpts


def merge_source_evidence(old, new):
    """Keep exact retrieved passages, reading provenance and indexed contexts.

    New nonempty metadata wins. A full-text flag alone never promotes an empty
    incoming record. The compatibility focused_reading view contains the union
    of actual saved passages; focused_readings retains each original selection.
    """
    result = _metadata(old, new)
    readings = _unique(_readings(old) + _readings(new))
    legacy = _unique(_legacy_excerpts(old) + _legacy_excerpts(new))
    if readings or legacy:
        record = result.setdefault("record", {})
        texts = []
        if readings:
            passages = _unique([p for reading in readings for p in _passages(reading)])
            record["focused_readings"] = readings
            record["focused_reading"] = {
                **copy.deepcopy(readings[-1]), "passages": passages,
                "passage_scope": "union_of_saved_focused_readings",
                "focuses": _unique([r["focus"] for r in readings if r.get("focus")]),
                "coverage_note": "Only these retrieved passages were reviewed, across the saved reading focuses. This does not establish whole-paper, figure or supplement coverage.",
            }
            texts.extend((str(p.get("section") or "") + ": " if p.get("section") else "") + p["text"] for p in passages)
        if legacy:
            record["full_text_excerpt_history"] = legacy
            texts.extend(e["excerpt"] for e in legacy if e.get("excerpt"))
        result["coverage"] = "full_text_excerpts"
        result["excerpt"] = "\n\n".join(_unique(texts))
        limitation = next((r.get("limitation") for r in reversed(readings) if r.get("limitation")), None)
        if not limitation:
            limitation = next((s.get("limitation") for s in (new, old)
                               if s.get("coverage") == "full_text_excerpts" and s.get("excerpt") and s.get("limitation")), None)
        result["limitation"] = limitation or "Only the saved full-text excerpts were reviewed; whole-paper, figure and supplement coverage is not established."
    else:
        # Keep useful previous text when a fresh search returns metadata only.
        selected = new if str(new.get("excerpt") or "").strip() else old
        if selected:
            for key in ("coverage", "excerpt", "limitation"):
                if key in selected:
                    result[key] = copy.deepcopy(selected[key])
        if result.get("coverage") == "full_text_excerpts":
            result["coverage"] = "metadata"

    group = result.get("paper_group")
    if group:
        # Multiple contexts for one indexed record are retained without
        # inflating the count of records or independently supporting papers.
        if group.get("record_ids"):
            group["record_count"] = len(group["record_ids"])
    return result
