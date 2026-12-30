from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from runtime.project_paths import amp_database_root, runtime_root

from ..datahub.ingestion_service import AMPDataIngestionService
from ..datahub.repository import AMPDataRepository
from ..datahub.search_service import AMPDatabaseService
from ..datahub.saved_sources import ingest_saved_sources
from ..data_quality.literature_audit import audit_literature_manifest
from ..data_quality.validators import write_jsonl
from ..formulation.normalization import normalize_formulation_type
from ..formulation.repository import evidence_status, save_evidence_cards
from ..formulation.schemas import EvidenceLevel, FormulationEvidenceCard, SourceType
from ..formulation.seed_evidence import curated_formulation_seed_cards
from ..literature.query_matrix import (
    amp_literature_queries,
    formulation_literature_queries,
    query_matrix_summary,
    resolve_literature_sources,
)
from ..literature.repository import build_literature_database
from ..tools.database_search import load_local_amp_records
from ..tools.evidence_schema import audit_evidence_records, stable_evidence_id, utc_now
from ..tools.literature_mcp import search_literature_all


AMP_LITERATURE_QUERIES = amp_literature_queries(include_formulation_context=True)
FORMULATION_LITERATURE_QUERIES = formulation_literature_queries()


def data_preparation_root() -> Path:
    root = runtime_root() / "data_preparation"
    root.mkdir(parents=True, exist_ok=True)
    return root


def knowledge_root() -> Path:
    root = runtime_root() / "knowledge"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _knowledge_artifact_paths() -> dict[str, Path]:
    root = knowledge_root()
    return {
        "literature_records": root / "literature_records.jsonl",
        "claim_cards": root / "claim_cards.jsonl",
        "answerability": root / "knowledge_answerability_report.json",
    }


def _write_literature_artifacts(manifest_path: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    audit = audit_literature_manifest(manifest_path)
    paths = _knowledge_artifact_paths()
    write_jsonl(paths["literature_records"], audit.get("literature_records", []))
    write_jsonl(paths["claim_cards"], audit.get("claim_cards", []))
    _write_json(paths["answerability"], audit.get("answerability", {}))
    sqlite_status = build_literature_database(manifest)
    return {
        "literature_records_path": str(paths["literature_records"]),
        "claim_cards_path": str(paths["claim_cards"]),
        "answerability_path": str(paths["answerability"]),
        "sqlite": {
            "db_path": sqlite_status.get("db_path"),
            "literature_record_count": sqlite_status.get("literature_record_count"),
            "claim_card_count": sqlite_status.get("claim_card_count"),
            "source_counts": sqlite_status.get("source_counts", {}),
        },
        "deduplicated_record_count": len(audit.get("literature_records", []) or []),
        "claim_card_count": len(audit.get("claim_cards", []) or []),
        "answerability": audit.get("answerability", {}),
        "issues": audit.get("issues", []),
    }


def _source_counts(rows: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        source = str(row.get("source_database") or row.get("source_name") or "unknown")
        counts[source] = counts.get(source, 0) + 1
    return dict(sorted(counts.items()))


def _ingestion_run_summary(run: Any) -> dict[str, Any]:
    warnings = list(getattr(run, "warnings", []) or [])
    warning_counts = Counter(str(item) for item in warnings if item)
    return {
        "run_id": getattr(run, "run_id", ""),
        "source_id": getattr(run, "source_id", ""),
        "started_at": getattr(run, "started_at", ""),
        "finished_at": getattr(run, "finished_at", ""),
        "status": getattr(run, "status", ""),
        "records_seen": getattr(run, "records_seen", 0),
        "records_imported": getattr(run, "records_imported", 0),
        "records_updated": getattr(run, "records_updated", 0),
        "records_skipped": getattr(run, "records_skipped", 0),
        "error_count": len(getattr(run, "errors", []) or []),
        "errors": list(getattr(run, "errors", []) or [])[:25],
        "warning_count": len(warnings),
        "warning_types": dict(sorted(warning_counts.items())),
        "manifest_path": getattr(run, "manifest_path", ""),
    }


def _paper_key(paper: dict[str, Any]) -> str:
    return str(paper.get("doi") or paper.get("pmid") or paper.get("pmcid") or paper.get("url") or paper.get("title") or "")


def _safe_citation(paper: dict[str, Any]) -> str:
    parts = [str(paper.get("title") or "").strip()]
    journal = str(paper.get("journal") or "").strip()
    year = str(paper.get("year") or "").strip()
    if journal or year:
        parts.append(", ".join(item for item in [journal, year] if item))
    doi = str(paper.get("doi") or "").strip()
    pmid = str(paper.get("pmid") or "").strip()
    if doi:
        parts.append(f"doi:{doi}")
    elif pmid:
        parts.append(f"PMID:{pmid}")
    return " | ".join(item for item in parts if item)


def _formulation_card_from_paper(paper: dict[str, Any], query: str) -> FormulationEvidenceCard | None:
    title = str(paper.get("title") or "").strip()
    abstract = str(paper.get("abstract") or "").strip()
    if not title:
        return None
    formulation_type = normalize_formulation_type(f"{query} {title} {abstract}")
    source_name = str(paper.get("source_name") or paper.get("source") or "literature_metadata")
    url = str(paper.get("source_url") or paper.get("url") or "").strip()
    doi = str(paper.get("doi") or "").strip()
    pmid = str(paper.get("pmid") or "").strip()
    if not url and pmid:
        url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    if not url and doi:
        url = f"https://doi.org/{doi}"
    reviewish = "review" in title.lower()
    return FormulationEvidenceCard(
        evidence_id=stable_evidence_id("FORM-LIT", source_name, doi, pmid, title),
        claim=(
            "Literature metadata record discusses AMP formulation, carrier, delivery, "
            f"or material-context evidence relevant to {getattr(formulation_type, 'value', formulation_type)} review."
        ),
        source_type=SourceType.LITERATURE,
        source_name=source_name,
        source_url=url,
        license=str(paper.get("license") or "metadata_only"),
        retrieved_at=str(paper.get("retrieved_at") or utc_now()),
        provenance=str(paper.get("provenance") or f"{source_name} metadata API via AMPilot data preparation"),
        formulation_type=formulation_type,
        evidence_level=EvidenceLevel.REVIEW if reviewish else EvidenceLevel.PRIMARY_REPORT,
        limitation="Metadata/abstract-derived formulation evidence only; not a recipe, protocol, or compatibility claim.",
        use_in_decision="Use as citation-backed formulation context for human review questions.",
        citation=_safe_citation(paper),
        url_or_ref=url or doi or pmid or source_name,
        assay_context="literature metadata/abstract context only; not an executable recommendation",
    )


def prepare_amp_database(max_records: int | None = None, *, rebuild: bool = False) -> dict[str, Any]:
    from runtime.project_paths import amp_database_root
    if (amp_database_root() / "explorer").exists():
        from amp.datahub.search_service import get_amp_database_service
        if rebuild:
            raise ValueError("The imported catalog is immutable. Build and verify a new catalog snapshot; legacy ingestion cannot overwrite it.")
        service=get_amp_database_service()
        status=service.status()
        return {"component":"amp_database","status":"ready","catalog_format":status["catalog_format"],
                "record_count":status["total_records"],"unique_sequence_count":status["total_records"],
                "source_counts":status["source_counts"],"index_reused":True,"saved_sources":[],
                "run":{"status":"verified_imported_snapshot"},"source_snapshot":status["source_snapshot"]}
    repository = AMPDataRepository()
    service = AMPDatabaseService(repository)
    existing_count = repository.count_records()
    saved_sources = []
    if rebuild or existing_count == 0:
        run_summary = _ingestion_run_summary(
            AMPDataIngestionService(repository).ingest_local_repository(dry_run=False, max_records=max_records)
        )
        remaining = None if max_records is None else max(0, max_records - run_summary["records_seen"])
        saved_sources = ingest_saved_sources(repository, max_records=remaining)
        service._initialized = False
    else:
        run_summary = {
            "run_id": "",
            "source_id": "local_repository",
            "started_at": "",
            "finished_at": "",
            "status": "skipped_existing_index",
            "records_seen": 0,
            "records_imported": 0,
            "records_updated": 0,
            "records_skipped": 0,
            "error_count": 0,
            "errors": [],
            "warning_count": 0,
            "warning_types": {},
            "manifest_path": "",
        }
    status = service.status()
    return {
        "component": "amp_database",
        "status": "ready",
        "run": run_summary,
        "db_path": status.get("db_path"),
        "record_count": status.get("record_count"),
        "unique_sequence_count": status.get("unique_sequence_count"),
        "source_counts": status.get("source_counts", {}),
        "index_reused": not rebuild and existing_count > 0,
        "saved_sources": saved_sources,
    }


def prepare_knowledge_base(
    *,
    online_literature: bool = False,
    literature_max_results: int = 5,
    literature_sources: list[str] | None = None,
    literature_query_budget: int | None = None,
) -> dict[str, Any]:
    records = load_local_amp_records()
    unique_sequences = {str(row.get("sequence") or "").strip().upper() for row in records if row.get("sequence")}
    unique_sequences.discard("")
    local_manifest = {
        "schema": "ampilot_local_knowledge_manifest_v1",
        "created_at": utc_now(),
        "record_count": len(records),
        "unique_sequence_count": len(unique_sequences),
        "source_counts": _source_counts(records),
        "source_paths": [
            str(amp_database_root() / "json" / "apd_data.json"),
            str(amp_database_root() / "json" / "dramp_integrated_clean.json"),
            str(amp_database_root() / "json" / "dbaasp_cleaned_details.json"),
        ],
        "sequence_policy": "raw_sequences_hidden_by_default",
        "retrieval_policy": "local_database_metadata_and_source_attribution",
    }
    local_manifest_path = _write_json(knowledge_root() / "local_amp_kb_manifest.json", local_manifest)

    literature_payloads: list[dict[str, Any]] = []
    papers_by_key: dict[str, dict[str, Any]] = {}
    claims: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    resolved_sources = resolve_literature_sources(literature_sources, default="fast")
    queries = amp_literature_queries(include_formulation_context=True, budget=literature_query_budget)
    if online_literature:
        for query in queries:
            try:
                result = search_literature_all(
                    query,
                    max_results=literature_max_results,
                    sources=resolved_sources,
                )
                for source_error in result.get("errors", []) or []:
                    if isinstance(source_error, dict):
                        errors.append({"query": query, **source_error})
                literature_payloads.append(result)
                for paper in result.get("papers", []) or []:
                    key = _paper_key(paper)
                    if key:
                        papers_by_key[key] = paper
                claims.extend([claim for claim in result.get("claims", []) or [] if isinstance(claim, dict)])
            except Exception as exc:
                errors.append({"query": query, "error": str(exc)[:500]})

    literature_manifest = {
        "schema": "ampilot_literature_manifest_v1",
        "created_at": utc_now(),
        "online_literature_enabled_for_this_run": online_literature,
        "default_online_literature_enabled_in_app": False,
        "queries": queries,
        "query_count": len(queries),
        "query_matrix": query_matrix_summary(),
        "sources": resolved_sources,
        "paper_count": len(papers_by_key),
        "claim_count": len(claims),
        "papers": list(papers_by_key.values()),
        "claims": claims,
        "audit": audit_evidence_records(claims),
        "errors": errors,
        "policy": "official metadata/abstract APIs only; restricted full text and operational biological instructions are not stored",
    }
    literature_manifest_path = _write_json(knowledge_root() / "literature_metadata_manifest.json", literature_manifest)
    literature_artifacts = _write_literature_artifacts(literature_manifest_path, literature_manifest)
    return {
        "component": "knowledge_base",
        "status": "ready",
        "local_manifest_path": str(local_manifest_path),
        "literature_manifest_path": str(literature_manifest_path),
        "literature_records_path": literature_artifacts.get("literature_records_path"),
        "claim_cards_path": literature_artifacts.get("claim_cards_path"),
        "answerability_path": literature_artifacts.get("answerability_path"),
        "literature_db_path": (literature_artifacts.get("sqlite") or {}).get("db_path"),
        "local_record_count": len(records),
        "literature_paper_count": len(papers_by_key),
        "literature_record_count": literature_artifacts.get("deduplicated_record_count", 0),
        "literature_claim_count": literature_artifacts.get("claim_card_count", len(claims)),
        "literature_source_counts": (literature_artifacts.get("sqlite") or {}).get("source_counts", {}),
        "answerability": literature_artifacts.get("answerability", {}),
        "queries": queries,
        "sources": resolved_sources,
        "errors": errors,
    }


def prepare_formulation_database(
    *,
    online_literature: bool = False,
    literature_max_results: int = 5,
    literature_sources: list[str] | None = None,
    literature_query_budget: int | None = None,
) -> dict[str, Any]:
    cards = curated_formulation_seed_cards()
    seen_evidence_ids = {card.evidence_id for card in cards}
    errors: list[dict[str, Any]] = []
    papers_by_key: dict[str, dict[str, Any]] = {}
    resolved_sources = resolve_literature_sources(literature_sources, default="fast")
    queries = formulation_literature_queries(budget=literature_query_budget)
    if online_literature:
        for query in queries:
            try:
                result = search_literature_all(
                    query,
                    max_results=literature_max_results,
                    sources=resolved_sources,
                )
                for source_error in result.get("errors", []) or []:
                    if isinstance(source_error, dict):
                        errors.append({"query": query, **source_error})
                for paper in result.get("papers", []) or []:
                    key = _paper_key(paper)
                    if key:
                        papers_by_key[key] = paper
                    card = _formulation_card_from_paper(paper, query)
                    if card is not None and card.evidence_id not in seen_evidence_ids:
                        seen_evidence_ids.add(card.evidence_id)
                        cards.append(card)
            except Exception as exc:
                errors.append({"query": query, "error": str(exc)[:500]})

    path = save_evidence_cards(cards)
    manifest = {
        "schema": "ampilot_formulation_database_manifest_v1",
        "created_at": utc_now(),
        "evidence_path": str(path),
        "record_count": len(cards),
        "seed_record_count": len(curated_formulation_seed_cards()),
        "literature_record_count": max(0, len(cards) - len(curated_formulation_seed_cards())),
        "online_literature_enabled_for_this_run": online_literature,
        "queries": queries,
        "query_count": len(queries),
        "query_matrix": query_matrix_summary(),
        "sources": resolved_sources,
        "paper_count": len(papers_by_key),
        "status": evidence_status(path),
        "errors": errors,
        "policy": "high-level formulation evidence only; no recipe, SOP, operating parameter, or clinical recommendation",
    }
    manifest_path = _write_json(path.parent / "formulation_manifest.json", manifest)
    return {
        "component": "formulation_database",
        "status": "ready",
        "evidence_path": str(path),
        "manifest_path": str(manifest_path),
        "record_count": len(cards),
        "literature_record_count": max(0, len(cards) - len(curated_formulation_seed_cards())),
        "paper_count": len(papers_by_key),
        "queries": queries,
        "sources": resolved_sources,
        "errors": errors,
    }


def prepare_all_data(
    *,
    online_literature: bool = False,
    literature_max_results: int = 5,
    literature_sources: list[str] | None = None,
    literature_query_budget: int | None = None,
    max_amp_records: int | None = None,
    rebuild_amp_db: bool = False,
) -> dict[str, Any]:
    amp = prepare_amp_database(max_records=max_amp_records, rebuild=rebuild_amp_db)
    knowledge = prepare_knowledge_base(
        online_literature=online_literature,
        literature_max_results=literature_max_results,
        literature_sources=literature_sources,
        literature_query_budget=literature_query_budget,
    )
    formulation = prepare_formulation_database(
        online_literature=online_literature,
        literature_max_results=literature_max_results,
        literature_sources=literature_sources,
        literature_query_budget=literature_query_budget,
    )
    manifest_path = data_preparation_root() / "manifest.json"
    manifest = {
        "schema": "ampilot_data_preparation_manifest_v1",
        "created_at": utc_now(),
        "status": "ready",
        "components": {
            "amp_database": amp,
            "knowledge_base": knowledge,
            "formulation_database": formulation,
        },
        "runtime_root": str(runtime_root()),
        "online_literature_enabled_for_this_run": online_literature,
        "literature_query_budget": literature_query_budget,
        "app_default_online_literature_enabled": False,
        "policy": {
            "raw_sequences": "hidden_by_default",
            "literature": "official metadata/abstract APIs only when explicitly requested",
            "formulation": "review context only; no executable formulation instructions",
        },
        "manifest_path": str(manifest_path),
    }
    _write_json(manifest_path, manifest)
    return manifest


def summarize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    components = manifest.get("components", {})
    amp = components.get("amp_database", {})
    knowledge = components.get("knowledge_base", {})
    formulation = components.get("formulation_database", {})
    run = amp.get("run", {})
    return {
        "schema": "ampilot_data_preparation_summary_v1",
        "status": manifest.get("status"),
        "created_at": manifest.get("created_at"),
        "manifest_path": manifest.get("manifest_path"),
        "runtime_root": manifest.get("runtime_root"),
        "online_literature_enabled_for_this_run": manifest.get("online_literature_enabled_for_this_run"),
        "amp_database": {
            "db_path": amp.get("db_path"),
            "index_reused": amp.get("index_reused"),
            "saved_sources": amp.get("saved_sources", []),
            "record_count": amp.get("record_count"),
            "unique_sequence_count": amp.get("unique_sequence_count"),
            "source_counts": amp.get("source_counts", {}),
            "records_seen": run.get("records_seen"),
            "records_imported": run.get("records_imported"),
            "records_skipped": run.get("records_skipped"),
            "warning_count": run.get("warning_count"),
            "warning_types": run.get("warning_types", {}),
        },
        "knowledge_base": {
            "local_manifest_path": knowledge.get("local_manifest_path"),
            "literature_manifest_path": knowledge.get("literature_manifest_path"),
            "literature_db_path": knowledge.get("literature_db_path"),
            "literature_records_path": knowledge.get("literature_records_path"),
            "claim_cards_path": knowledge.get("claim_cards_path"),
            "local_record_count": knowledge.get("local_record_count"),
            "literature_paper_count": knowledge.get("literature_paper_count"),
            "literature_record_count": knowledge.get("literature_record_count"),
            "literature_claim_count": knowledge.get("literature_claim_count"),
            "source_counts": knowledge.get("literature_source_counts", {}),
            "query_count": len(knowledge.get("queries", []) or []),
            "sources": knowledge.get("sources", []),
            "error_count": len(knowledge.get("errors", []) or []),
        },
        "formulation_database": {
            "evidence_path": formulation.get("evidence_path"),
            "manifest_path": formulation.get("manifest_path"),
            "record_count": formulation.get("record_count"),
            "literature_record_count": formulation.get("literature_record_count"),
            "paper_count": formulation.get("paper_count"),
            "query_count": len(formulation.get("queries", []) or []),
            "sources": formulation.get("sources", []),
            "error_count": len(formulation.get("errors", []) or []),
        },
        "policy": manifest.get("policy", {}),
    }
