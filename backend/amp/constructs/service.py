"""Part-library lookup and sequence-backed construct previews for the research agent."""
from __future__ import annotations

import json

import re

import sqlite3

from typing import Any

from runtime.project_paths import runtime_root

from .schemas import BackboneRecord, ConstructPreviewRequest, PartRecord

from .seed_data import BACKBONES, PARTS

SLOTS = ["promoter", "rbs", "tag", "linker", "insert", "terminator"]

def _dump(model: Any) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return model.model_dump()

def _normalize_route(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "chemical": "chemical_synthesis",
        "chemical_synthesis": "chemical_synthesis",
        "peptide_procurement": "chemical_synthesis",
        "procurement": "chemical_synthesis",
        "cellfree": "cell_free_expression",
        "cell_free": "cell_free_expression",
        "cell_free_expression": "cell_free_expression",
        "cellfree_expression": "cell_free_expression",
        "recombinant": "recombinant_expression",
        "expression": "recombinant_expression",
        "recombinant_expression": "recombinant_expression",
        "both": "both",
        "compare_both": "both",
        "compare_both_routes": "both",
        "undecided": "undecided",
    }
    return aliases.get(text, text or "undecided")

def route_options() -> dict[str, Any]:
    return {
        "schema": "ampilot_production_route_options_v1",
        "route_options": [
            {
                "route": "chemical_synthesis",
                "label": "Chemical synthesis",
                "when_to_use": "Use when the wetlab wants peptide procurement and analytical QC review without construct design.",
                "next_workspace": "Handoff packet",
                "included": ["candidate IDs", "deterministic peptide facts", "source evidence", "formulation caveats", "QC metadata checklist"],
                "not_included": ["part search", "plasmid map", "expression construct"],
            },
            {
                "route": "recombinant_expression",
                "label": "Recombinant expression",
                "when_to_use": "Use when the wetlab wants to review a virtual construct path after selecting candidate IDs.",
                "next_workspace": "Part and construct review",
                "included": ["part metadata", "backbone metadata", "deterministic structural checks", "circular map"],
                "not_included": ["host performance prediction", "expression yield prediction", "wetlab protocol"],
            },
            {
                "route": "cell_free_expression",
                "label": "Cell-free expression",
                "when_to_use": "Use when the team wants to compare template-based production review while avoiding part of the live-host tolerance question.",
                "next_workspace": "Template and export review",
                "included": ["route-specific caveats", "template metadata checklist", "cost and maturity review questions"],
                "not_included": ["platform recipe", "reaction setup", "yield prediction", "DNA sequence release"],
            },
            {
                "route": "both",
                "label": "Consider both routes",
                "when_to_use": "Use when the team wants side-by-side procurement and construct review questions.",
                "next_workspace": "Route comparison",
                "included": ["route-specific caveats", "metadata completeness", "human decision notes"],
                "not_included": ["automatic route choice", "final candidate choice"],
            },
            {
                "route": "undecided",
                "label": "Undecided",
                "when_to_use": "Use when the shortlist or formulation context needs more human review first.",
                "next_workspace": "Human review",
                "included": ["open questions", "missing metadata", "review actions"],
                "not_included": ["automatic route choice"],
            },
        ],
        "policy": _policy(),
    }

def _readiness(record: PartRecord | BackboneRecord) -> dict[str, Any]:
    fields = [
        bool(getattr(record, "source", "")),
        bool(getattr(record, "source_url", "")),
        bool(getattr(record, "sequence_hash", "")),
        bool(getattr(record, "references", [])),
        bool(getattr(record, "length_bp", None)),
        bool(getattr(record, "provenance_status", "")),
    ]
    score = round(sum(1 for item in fields if item) / len(fields), 3)
    missing = []
    if not getattr(record, "source_url", None):
        missing.append("source URL")
    if not getattr(record, "sequence_hash", None):
        missing.append("sequence hash")
    if not getattr(record, "references", None):
        missing.append("references")
    return {
        "score": score,
        "status": "documented-metadata" if score >= 0.8 else "metadata-incomplete",
        "missing": missing,
        "meaning": "Documentation coverage only. Source fingerprints do not mean a DNA sequence is loaded or verified here. This is not a biological performance score.",
    }

def _part_payload(part: PartRecord) -> dict[str, Any]:
    payload = _dump(part)
    payload["documentation_readiness"] = _readiness(part)
    return payload

def _backbone_payload(backbone: BackboneRecord) -> dict[str, Any]:
    payload = _dump(backbone)
    payload["documentation_readiness"] = _readiness(backbone)
    return payload

def _part_library_path():
    return runtime_root() / "part_libraries" / "part_libraries.sqlite"

def _sequence_hash(value):
    value = str(value or "").strip().lower()
    while value.startswith("sha256:"):
        value = value[7:]
    return "sha256:" + value if re.fullmatch(r"[a-f0-9]{64}", value) else None

def _part_library_connection() -> sqlite3.Connection | None:
    path = _part_library_path()
    if not path.exists():
        return None
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn

def _json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except Exception:
        return []
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    return []

def _library_search_text_clause() -> str:
    return (
        "lower(coalesce(record_id,'') || ' ' || coalesce(source_id,'') || ' ' || coalesce(name,'') || ' ' || "
        "coalesce(title,'') || ' ' || coalesce(description,'') || ' ' || coalesce(part_type,'') || ' ' || "
        "coalesce(tags_json,'') || ' ' || coalesce(provenance,''))"
    )

def _slot_like_patterns(slot: str) -> list[str]:
    key = str(slot or "").strip().lower()
    if key == "promoter":
        return ["%promoter%"]
    if key == "rbs":
        return ["%ribosome entry site%", "%ribosome binding%", "%rbs%"]
    if key == "tag":
        return ["%tag%", "%his%"]
    if key == "linker":
        return ["%linker%", "%assembly scar%"]
    if key == "terminator":
        return ["%terminator%"]
    return []

def _slot_from_library_row(row: sqlite3.Row, preferred_slot: str = "") -> str:
    preferred = str(preferred_slot or "").strip().lower()
    if preferred in SLOTS:
        return preferred
    text = " ".join(
        str(row[key] or "")
        for key in ("part_type", "name", "title", "description", "tags_json")
        if key in row.keys()
    ).lower()
    for slot in ("promoter", "rbs", "tag", "linker", "terminator"):
        if any(pattern.strip("%") in text for pattern in _slot_like_patterns(slot)):
            return slot
    return ""

def _library_part_from_row(row: sqlite3.Row, slot: str = "") -> PartRecord | None:
    resolved_slot = _slot_from_library_row(row, slot)
    if resolved_slot not in SLOTS or resolved_slot == "insert":
        return None
    source_url = str(row["source_url"] or row["external_source"] or "").strip() or None
    sequence_hash = str(row["sequence_sha256"] or "").strip()
    tags = _json_list(row["tags_json"])
    notes = [
        "public metadata candidate for review; not an expression-performance claim",
        f"source status: {row['status'] or 'not specified'}",
    ]
    if row["provenance"]:
        notes.append(str(row["provenance"])[:160])
    return PartRecord(
        part_id=str(row["record_id"]),
        name=str(row["title"] or row["name"] or row["source_id"] or row["record_id"])[:180],
        slot=resolved_slot,
        part_type=str(row["part_type"] or resolved_slot),
        source=str(row["source_library"] or "part library"),
        source_url=source_url,
        organism_context=", ".join(_json_list(row["chassis_json"])[:3]) or None,
        length_bp=int(row["sequence_length"]) if row["sequence_length"] else None,
        sequence_hash=_sequence_hash(sequence_hash),
        sequence_available=False,
        sequence_available_at_source=bool(row["sequence_available"]),
        sequence_status="source_fingerprint_only" if _sequence_hash(sequence_hash) else "not_loaded",
        provenance_status=str(row["status"] or "source-reported"),
        documentation_status="public metadata",
        references=[source_url] if source_url else [],
        tags=tags[:8],
        notes=notes[:4],
    )

def _library_parts_for_slot(slot: str, *, q: str = "", source: str = "", page_size: int = 20) -> list[PartRecord]:
    patterns = _slot_like_patterns(slot)
    if not patterns:
        return []
    conn = _part_library_connection()
    if conn is None:
        return []
    text_clause = _library_search_text_clause()
    where = ["coalesce(raw_sequence_stored, 0) = 0", "(" + " OR ".join([f"{text_clause} LIKE ?" for _ in patterns]) + ")"]
    params: list[Any] = [pattern for pattern in patterns]
    query = str(q or "").strip().lower()
    if query:
        where.append(f"{text_clause} LIKE ?")
        params.append(f"%{query}%")
    source_key = str(source or "").strip()
    if source_key:
        where.append("source_library = ?")
        params.append(source_key)
    limit = max(1, min(int(page_size or 20), 80))
    try:
        with conn:
            rows = conn.execute(
                f"""
                SELECT *
                FROM part_records
                WHERE {' AND '.join(where)}
                ORDER BY
                  CASE WHEN lower(coalesce(part_type,'')) LIKE ? THEN 0 ELSE 1 END,
                  source_library,
                  name,
                  source_id
                LIMIT ?
                """,
                [*params, f"%{slot.lower()}%", limit],
            ).fetchall()
    finally:
        conn.close()
    parts: list[PartRecord] = []
    seen: set[str] = set()
    for row in rows:
        part = _library_part_from_row(row, slot)
        if not part or part.part_id in seen:
            continue
        seen.add(part.part_id)
        parts.append(part)
    return parts

def _library_part_by_id(part_id: str) -> PartRecord | None:
    text = str(part_id or "").strip()
    if not text:
        return None
    conn = _part_library_connection()
    if conn is None:
        return None
    try:
        with conn:
            row = conn.execute("SELECT * FROM part_records WHERE record_id = ?", (text,)).fetchone()
    finally:
        conn.close()
    return _library_part_from_row(row) if row is not None else None

def _library_backbone_from_row(row: sqlite3.Row) -> BackboneRecord | None:
    if not any(term in " ".join(str(row[k] or "") for k in ("part_type", "name", "title")).lower() for term in ("plasmid", "vector", "backbone")):
        return None
    length = int(row["sequence_length"] or 0)
    source_url = str(row["source_url"] or row["external_source"] or "").strip() or None
    sequence_hash = str(row["sequence_sha256"] or "").strip()
    notes = [
        "public plasmid metadata candidate for review; not a host-compatibility or build-readiness claim",
    ]
    if row["provenance"]:
        notes.append(str(row["provenance"])[:160])
    chassis = _json_list(row["chassis_json"])
    return BackboneRecord(
        backbone_id=str(row["record_id"]),
        name=str(row["title"] or row["name"] or row["source_id"] or row["record_id"])[:180],
        source=str(row["source_library"] or "part library"),
        source_url=source_url,
        length_bp=length or None,
        copy_category="source metadata",
        marker_category="not specified",
        host_context=", ".join(chassis[:3]) if chassis else "host metadata not specified",
        sequence_hash=_sequence_hash(sequence_hash),
        sequence_available=False,
        sequence_available_at_source=bool(row["sequence_available"]),
        sequence_status="source_fingerprint_only" if _sequence_hash(sequence_hash) else "not_loaded",
        provenance_status=str(row["status"] or "source-reported"),
        documentation_status="public plasmid metadata",
        references=[source_url] if source_url else [],
        notes=notes[:3],
    )

def _library_backbones(q: str = "", page_size: int = 40) -> list[BackboneRecord]:
    conn = _part_library_connection()
    if conn is None:
        return []
    text_clause = _library_search_text_clause()
    where = ["coalesce(raw_sequence_stored, 0) = 0", f"({text_clause} LIKE ? OR {text_clause} LIKE ? OR {text_clause} LIKE ?)"]
    params: list[Any] = ["%plasmid%", "%vector%", "%backbone%"]
    query = str(q or "").strip().lower()
    if query:
        where.append(f"{text_clause} LIKE ?")
        params.append(f"%{query}%")
    limit = max(1, min(int(page_size or 40), 80))
    try:
        with conn:
            rows = conn.execute(
                f"""
                SELECT *
                FROM part_records
                WHERE {' AND '.join(where)}
                ORDER BY
                  CASE WHEN lower(coalesce(part_type,'')) LIKE '%plasmid%' THEN 0 ELSE 1 END,
                  source_library,
                  name,
                  source_id
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
    finally:
        conn.close()
    out: list[BackboneRecord] = []
    seen: set[str] = set()
    for row in rows:
        backbone = _library_backbone_from_row(row)
        if not backbone or backbone.backbone_id in seen:
            continue
        seen.add(backbone.backbone_id)
        out.append(backbone)
    return out

def _library_backbone_by_id(backbone_id: str) -> BackboneRecord | None:
    text = str(backbone_id or "").strip()
    if not text:
        return None
    conn = _part_library_connection()
    if conn is None:
        return None
    try:
        with conn:
            row = conn.execute("SELECT * FROM part_records WHERE record_id = ?", (text,)).fetchone()
    finally:
        conn.close()
    return _library_backbone_from_row(row) if row is not None else None

def _resolve_part_records(part_ids: list[str]) -> list[PartRecord]:
    seed_by_id = {part.part_id: part for part in PARTS}
    out: list[PartRecord] = []
    seen: set[str] = set()
    for raw_id in part_ids:
        part_id = str(raw_id or "").strip()
        if not part_id or part_id in seen:
            continue
        part = seed_by_id.get(part_id) or _library_part_by_id(part_id)
        if not part:
            raise ValueError("Unknown part ID: " + part_id + ". Search the parts library and use an exact returned ID.")
        seen.add(part.part_id)
        out.append(part)
    return out

def _resolve_backbone(backbone_id: str | None) -> BackboneRecord:
    text = str(backbone_id or "").strip()
    if text:
        match = next((item for item in BACKBONES if item.backbone_id == text), None)
        if match:
            return match
        library = _library_backbone_by_id(text)
        if library:
            return library
        raise ValueError("Unknown backbone ID: " + text + ". Search the backbone library and use an exact returned ID.")
    return BackboneRecord(backbone_id="UNSELECTED",name="Backbone not selected",source="Researcher choice pending",length_bp=None,copy_category="unknown",marker_category="unknown",host_context="unknown",documentation_status="unselected")

def search_parts(q: str = "", slot: str = "", source: str = "", page_size: int = 50) -> dict[str, Any]:
    query = q.strip().lower()
    slot_key = slot.strip().lower()
    source_key = source.strip().lower()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for part in PARTS:
        haystack = " ".join(
            [
                part.part_id,
                part.name,
                part.slot,
                part.part_type,
                part.source,
                " ".join(part.tags),
                " ".join(part.notes),
            ]
        ).lower()
        if query and query not in haystack:
            continue
        if slot_key and slot_key not in part.slot.lower():
            continue
        if source_key and source_key not in part.source.lower():
            continue
        rows.append(_part_payload(part))
        seen.add(part.part_id)
    limit = max(1, min(int(page_size or 50), 100))
    if slot_key:
        library_parts = _library_parts_for_slot(slot_key, q=q, source=source, page_size=max(1, limit - len(rows)))
    else:
        per_slot = max(4, min(16, limit // max(1, len(SLOTS) - 1)))
        library_parts = []
        for slot_name in (slot for slot in SLOTS if slot != "insert"):
            library_parts.extend(_library_parts_for_slot(slot_name, q=q, source=source, page_size=per_slot))
    for part in library_parts:
        if part.part_id in seen:
            continue
        seen.add(part.part_id)
        rows.append(_part_payload(part))
    return {
        "schema": "ampilot_part_search_v1",
        "count": len(rows),
        "parts": rows[:limit],
        "slots": SLOTS,
        "sources": sorted({str(row.get("source") or "") for row in rows if str(row.get("source") or "").strip()}),
        "library_policy": "curated defaults first; public metadata candidates follow; raw sequences are not returned",
        "policy": _policy(),
    }

def search_backbones(q: str = "", page_size: int = 50) -> dict[str, Any]:
    query = q.strip().lower()
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for backbone in BACKBONES:
        haystack = " ".join([backbone.backbone_id, backbone.name, backbone.source, backbone.host_context, " ".join(backbone.notes)]).lower()
        if query and query not in haystack:
            continue
        rows.append(_backbone_payload(backbone))
        seen.add(backbone.backbone_id)
    limit = max(1, min(int(page_size or 50), 100))
    for backbone in _library_backbones(q=q, page_size=max(1, limit - len(rows))):
        if backbone.backbone_id in seen:
            continue
        seen.add(backbone.backbone_id)
        rows.append(_backbone_payload(backbone))
    return {
        "schema": "ampilot_backbone_search_v1",
        "count": len(rows),
        "backbones": rows[:limit],
        "library_policy": "curated defaults first; public plasmid metadata candidates follow; raw sequences are not returned",
        "policy": _policy(),
    }

def construct_preview(request: ConstructPreviewRequest, *, candidate_metadata=None, sequence_record=None, expression_concept=None) -> dict[str, Any]:
    route = _normalize_route(request.route)
    selected_ids = [str(item).strip() for item in request.selected_candidate_ids if str(item).strip()]
    if route == "chemical_synthesis":
        return _chemical_route_packet(selected_ids, request.formulation_context)
    if route == "cell_free_expression":
        return _cell_free_route_packet(selected_ids, request.formulation_context)
    if route not in {"recombinant_expression", "both"}:
        return _undecided_packet(selected_ids, request.formulation_context)
    selected_parts = _resolve_part_records([str(item) for item in request.selected_part_ids])
    if not selected_parts:
        selected_parts = _default_virtual_parts()
    backbone = _resolve_backbone(request.backbone_id)
    from .sequence_review import construct_artifacts
    identities = candidate_metadata or [{"candidate_id":cid,"identity_status":"not_resolved","mature_length_aa":None,"peptide_sha256":None} for cid in selected_ids]
    validation, map_artifact = construct_artifacts(_backbone_payload(backbone), [_part_payload(part) for part in selected_parts], identities, sequence_record, expression_concept)
    return {
        "schema": "ampilot_construct_preview_v1",
        "route": route,
        "selected_candidate_ids": selected_ids,
        "candidate_identities": identities,
        "sequence_record": sequence_record,
        "expression_concept": expression_concept,
        "build_ready": False,
        "backbone": _backbone_payload(backbone),
        "parts": [_part_payload(part) for part in selected_parts],
        "structural_validation": validation,
        "circular_plasmid_map": map_artifact,
        "exports": {
            "svg_available": True,
            "png_available": False,
            "pdf_available": False,
            "sbol3_available": False,
            "genbank_available": False,
            "json_available": True,
            "raw_sequence_gate": "required before sequence-bearing export",
        },
        "policy": _policy(),
    }

def _default_virtual_parts() -> list[PartRecord]:
    return [PartRecord(part_id="CONCEPT-"+slot.upper(),name=name,slot=slot,part_type="concept_role",source="Unselected architecture role",documentation_status="unselected",notes=["No library part or DNA sequence has been selected."]) for slot,name in [("promoter","Promoter to choose"),("rbs","Translation initiation to choose"),("insert","Candidate-dependent mature peptide"),("terminator","Termination to choose")]]

def _chemical_route_packet(selected_ids: list[str], formulation_context: str | None) -> dict[str, Any]:
    return {
        "schema": "ampilot_route_packet_v1",
        "route": "chemical_synthesis",
        "selected_candidate_ids": selected_ids,
        "next_human_action": "Confirm which candidate IDs should enter procurement-style review.",
        "review_sections": [
            "identity and purity metadata",
            "counterion and modification fields",
            "analytical QC evidence",
            "formulation caveats",
            "batch and reviewer notes",
        ],
        "formulation_context": formulation_context or "not specified",
        "part_library_needed": False,
        "construct_needed": False,
        "policy": _policy(),
    }

def _cell_free_route_packet(selected_ids: list[str], formulation_context: str | None) -> dict[str, Any]:
    return {
        "schema": "ampilot_route_packet_v1",
        "route": "cell_free_expression",
        "selected_candidate_ids": selected_ids,
        "next_human_action": "Confirm whether cell-free production should remain a comparison branch or become the primary route.",
        "review_sections": [
            "template metadata checklist",
            "platform maturity and cost caveats",
            "mature AMP recovery uncertainty",
            "formulation caveats",
            "reviewer notes",
        ],
        "formulation_context": formulation_context or "not specified",
        "part_library_needed": "template metadata only",
        "construct_needed": "sequence-bearing template export remains gated",
        "policy": _policy(),
    }

def _undecided_packet(selected_ids: list[str], formulation_context: str | None) -> dict[str, Any]:
    return {
        "schema": "ampilot_route_packet_v1",
        "route": "undecided",
        "selected_candidate_ids": selected_ids,
        "next_human_action": "Choose chemical synthesis, recombinant expression, or both after shortlist review.",
        "formulation_context": formulation_context or "not specified",
        "part_library_needed": "only if recombinant expression is selected",
        "construct_needed": "only if recombinant expression is selected",
        "policy": _policy(),
    }

def _policy() -> dict[str, Any]:
    return {
        "allowed": [
            "deterministic structural checks",
            "metadata completeness",
            "source attribution",
            "coordinate-level plasmid map",
            "human review notes",
        ],
        "blocked": [
            "MIC prediction",
            "activity prediction",
            "toxicity prediction",
            "expression yield prediction",
            "host compatibility prediction",
            "formulation performance prediction",
            "wetlab protocol",
            "automatic final sequence selection",
        ],
        "raw_sequence_policy": "hidden by default; explicit local reviewer gate required for sequence-bearing exports",
    }
