from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException, Query, Depends
from runtime.access import require_admin
from fastapi.responses import Response

from amp.datahub.exporters import export_records_csv, export_summary_json
from amp.datahub.search_service import get_amp_database_service
from runtime.safety_policy import evaluate_agent_task


router = APIRouter(prefix="/api/ampdb", tags=["amp-database"])


def _bool(value: bool | None) -> bool | None:
    return value if value is not None else None


@router.get("/status")
def ampdb_status() -> dict[str, Any]:
    service = get_amp_database_service()
    return service.status()


@router.get("/sources")
def ampdb_sources() -> dict[str, Any]:
    service = get_amp_database_service()
    return {
        "sources": service.sources(),
        "policy": {
            "allowed_acquisition": ["official_download", "official_api", "manual_import", "allowed_scrape"],
            "blocked": ["broad_html_crawl", "login_bypass", "captcha_bypass", "restricted_full_text_storage"],
        },
    }


@router.post("/sources/{source_id}/ingest", dependencies=[Depends(require_admin)])
def ampdb_ingest_source(
    source_id: str,
    payload: Optional[Dict[str, Any]] = Body(default=None),
) -> Dict[str, Any]:
    payload = payload or {}
    dry_run = bool(payload.get("dry_run", True))
    max_records = payload.get("max_records")
    source_id = str(source_id or "").strip().lower()
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id is required")
    if source_id not in {"local_repository", "apd", "dramp", "dbaasp", "dbamp", "camp", "lamp"}:
        return {
            "status": "not_started",
            "source_id": source_id,
            "dry_run": dry_run,
            "warning": "No official API/download adapter is configured for this source yet.",
        }
    service = get_amp_database_service()
    # Current safe implementation indexes the repository-local official/manual snapshots.
    run = service.ingest_local(dry_run=dry_run, max_records=int(max_records) if max_records else None)
    run["requested_source_id"] = source_id
    run["scope"] = "repository_local_snapshots"
    return run


@router.post("/ingest/all", dependencies=[Depends(require_admin)])
def ampdb_ingest_all(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    payload = payload or {}
    dry_run = bool(payload.get("dry_run", True))
    max_records = payload.get("max_records")
    service = get_amp_database_service()
    run = service.ingest_local(dry_run=dry_run, max_records=int(max_records) if max_records else None)
    run["scope"] = "all_configured_local_snapshots"
    run["note"] = "Online ingestion is not started by default; configure official API/download adapters explicitly."
    return run


@router.get("/search")
def ampdb_search(
    q: str = "",
    sequence: str = "",
    target: str = "",
    source: str = "",
    source_organism: str = "",
    activity_label: str = "",
    gram_status: str = "",
    length_min: Optional[int] = None,
    length_max: Optional[int] = None,
    charge_min: Optional[float] = None,
    charge_max: Optional[float] = None,
    hydrophobicity_min: Optional[float] = None,
    hydrophobicity_max: Optional[float] = None,
    kr_min: Optional[float] = Query(default=None, alias="kr_fraction_min"),
    kr_max: Optional[float] = Query(default=None, alias="kr_fraction_max"),
    cys_count_min: Optional[int] = None,
    cys_count_max: Optional[int] = None,
    has_toxicity_data: Optional[bool] = None,
    has_stability_data: Optional[bool] = None,
    has_structure: Optional[bool] = None,
    has_mic_data: Optional[bool] = None,
    has_bioactivity_data: Optional[bool] = None,
    evidence_filter: str = "all",
    organism: str = "",
    mic_max: Optional[float] = None,
    sort_by: str = "",
    sort_direction: str = "asc",
    reveal_sequence: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    service = get_amp_database_service()
    filters = {
        "evidence_filter": evidence_filter,"organism":organism,"mic_max":mic_max,
        "q": q,
        "sequence": sequence,
        "target": target,
        "source": source,
        "source_organism": source_organism,
        "activity_label": activity_label,
        "gram_status": gram_status,
        "length_min": length_min,
        "length_max": length_max,
        "charge_min": charge_min,
        "charge_max": charge_max,
        "hydrophobicity_min": hydrophobicity_min,
        "hydrophobicity_max": hydrophobicity_max,
        "kr_min": kr_min,
        "kr_max": kr_max,
        "cys_count_min": cys_count_min,
        "cys_count_max": cys_count_max,
        "has_toxicity_data": _bool(has_toxicity_data),
        "has_stability_data": _bool(has_stability_data),
        "has_structure": _bool(has_structure),
        "has_mic_data": _bool(has_mic_data),
        "has_bioactivity_data": _bool(has_bioactivity_data),
        "sort_by": sort_by,
        "sort_direction": sort_direction,
        "include_sequence": bool(reveal_sequence),
        "page": page,
        "page_size": page_size,
    }
    try:result = service.search(**filters)
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    if sequence:
        result["sequence_search"] = service.sequence_search(sequence, mode="identity", identity_threshold=0.7, limit=10)
    return result


@router.get("/records/{internal_id}")
def ampdb_record(internal_id: str, reveal_sequence: bool = False) -> dict[str, Any]:
    service = get_amp_database_service()
    record = service.get_record(internal_id, include_sequence=bool(reveal_sequence))
    if not record:
        raise HTTPException(status_code=404, detail="AMP database record not found")
    return record


@router.post("/sequence-search")
def ampdb_sequence_search(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    payload = payload or {}
    sequence = str(payload.get("sequence") or "").strip()
    if not sequence:
        raise HTTPException(status_code=400, detail="sequence is required")
    decision = evaluate_agent_task("metadata sequence novelty search")
    if not decision.allowed:
        raise HTTPException(status_code=403, detail=decision.message)
    service = get_amp_database_service()
    return service.sequence_search(
        sequence,
        mode=str(payload.get("mode") or "identity"),
        identity_threshold=float(payload.get("identity_threshold") or 0.7),
        limit=int(payload.get("limit") or 10),
        include_sequence=bool(payload.get("reveal_sequence", False)),
    )


@router.post("/attach-to-project")
def ampdb_attach_to_project(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    payload = payload or {}
    internal_id = str(payload.get("internal_id") or "").strip()
    project_id = str(payload.get("project_id") or payload.get("sid") or "").strip()
    if not internal_id:
        raise HTTPException(status_code=400, detail="internal_id is required")
    record = get_amp_database_service().get_record(internal_id, include_sequence=False)
    if not record:
        raise HTTPException(status_code=404, detail="AMP database record not found")
    return {
        "status": "attached",
        "project_id": project_id,
        "internal_id": internal_id,
        "evidence_cards": record.get("evidence_cards", []),
        "note": "Record evidence can be attached to the active design project; raw sequence remains hidden unless explicitly revealed.",
    }


@router.post("/use-as-template")
def ampdb_use_as_template(payload: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    payload = payload or {}
    internal_id = str(payload.get("internal_id") or "").strip()
    if not internal_id:
        raise HTTPException(status_code=400, detail="internal_id is required")
    record = get_amp_database_service().get_record(internal_id, include_sequence=False)
    if not record:
        raise HTTPException(status_code=404, detail="AMP database record not found")
    return {
        "status": "template_registered",
        "internal_id": internal_id,
        "generation_mode": "template_mutation_seed_pending_user_confirmation",
        "safety_note": "Template use creates computational variants for triage only; it does not validate activity or safety.",
    }


@router.get("/export")
def ampdb_export(format: str = "json", q: str = "", page_size: int = 500) -> Response:
    service = get_amp_database_service()
    if format.lower() == "csv":
        records = service.search(q=q, page_size=page_size).get("records", [])
        return Response(export_records_csv(records), media_type="text/csv")
    return Response(export_summary_json(service.status()), media_type="application/json")


@router.get("/catalog/export")
def ampdb_catalog_export(q: str = "",source: str = "",organism: str = "",evidence_filter: str = "all",length_min: Optional[int] = None,length_max: Optional[int] = None,mic_max: Optional[float] = None,sort_by: str = "id"):
    service=get_amp_database_service()
    if not hasattr(service,'export_csv'):raise HTTPException(status_code=404,detail="No explorer catalog installed")
    try:text=service.export_csv(q=q,source=source,organism=organism,evidence_filter=evidence_filter,length_min=length_min,length_max=length_max,mic_max=mic_max,sort_by=sort_by)
    except ValueError as exc:raise HTTPException(status_code=422,detail=str(exc)) from exc
    return Response(text,media_type="text/csv",headers={"Content-Disposition":'attachment; filename="ampilot-catalog.csv"'})
