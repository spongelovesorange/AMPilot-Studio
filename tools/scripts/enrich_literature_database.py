#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "README.md").exists() and (parent / "requirements.txt").exists():
            return parent
    return Path(__file__).resolve().parents[2]


REPO_ROOT = _repo_root()
for _path in (REPO_ROOT / "backend", REPO_ROOT / "packages" / "amp-select"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from runtime.project_paths import runtime_root
from amp.data_quality.coverage_matrix import build_formulation_coverage_matrix
from amp.data_quality.literature_audit import audit_literature_manifest
from amp.data_quality.validators import contains_sop_like_text, read_json, write_json, write_jsonl
from amp.formulation.literature_expander import (
    extract_evidence_snippet,
    extract_amp_refs,
    CARRIER_PATTERNS,
    CONCERN_PATTERNS,
    EFFECT_PATTERNS,
    _matches,
)
from amp.formulation.repository import default_evidence_path, save_evidence_cards
from amp.formulation.schemas import FormulationEvidenceCard
from amp.ingestion.build_knowledge_corpus import build_amp_knowledge_corpus
from amp.literature.repository import build_literature_database
from amp.tools.evidence_schema import utc_now
from amp.tools.literature_mcp import fetch_pubmed_efetch, fetch_europe_pmc_full_text_context


DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s|;,]+", flags=re.I)
PMID_URL_RE = re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", flags=re.I)
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _unique(values: list[Any], limit: int | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = _clean(value)
        key = text.lower()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
        if limit is not None and len(out) >= limit:
            break
    return out


def _chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[idx : idx + size] for idx in range(0, len(values), size)]


def _key_values(row: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for key in ("doi", "pmid", "pmcid", "literature_id"):
        value = _clean(row.get(key)).lower()
        if value:
            out.append(f"{key}:{value}")
    title = _clean(row.get("title")).lower()
    if title:
        out.append(f"title:{title}")
    return out


def _index_literature(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for row in rows:
        for key in _key_values(row):
            index[key] = row
    return index


def _merge_record(record: dict[str, Any], incoming: dict[str, Any]) -> bool:
    changed = False
    for field in [
        "title",
        "doi",
        "pmid",
        "pmcid",
        "year",
        "journal",
        "publication_type",
        "first_publication_date",
        "abstract_source",
        "context_source",
        "enrichment_status",
        "enriched_at",
        "retrieved_at",
        "provenance",
        "license",
    ]:
        if not record.get(field) and incoming.get(field):
            record[field] = incoming.get(field)
            changed = True
    if len(_clean(incoming.get("abstract"))) > len(_clean(record.get("abstract"))):
        record["abstract"] = incoming.get("abstract")
        record["abstract_source"] = incoming.get("abstract_source") or incoming.get("provenance") or record.get("abstract_source", "")
        changed = True
    for field in ["authors", "context_snippets"]:
        merged = _unique(list(record.get(field) or []) + list(incoming.get(field) or []), limit=30 if field == "authors" else 12)
        if merged != list(record.get(field) or []):
            record[field] = merged
            changed = True
    for field in ["is_open_access", "has_full_text", "has_pdf"]:
        merged = bool(record.get(field) or incoming.get(field))
        if merged != bool(record.get(field)):
            record[field] = merged
            changed = True
    attributions = list(record.get("source_attributions") or [])
    source_url = _clean(incoming.get("source_url") or incoming.get("url"))
    if incoming.get("source_name") or source_url or incoming.get("provenance"):
        attr = {
            "source_name": incoming.get("source_name") or incoming.get("source") or "literature_enrichment",
            "source_url": source_url,
            "license": incoming.get("license") or "metadata_only",
            "retrieved_at": incoming.get("retrieved_at") or utc_now(),
            "provenance": incoming.get("provenance") or "literature enrichment",
            "doi": incoming.get("doi") or record.get("doi") or "",
            "pmid": incoming.get("pmid") or record.get("pmid") or "",
            "pmcid": incoming.get("pmcid") or record.get("pmcid") or "",
        }
        key = tuple(str(attr.get(k) or "").lower() for k in ["source_name", "source_url", "doi", "pmid"])
        existing = {
            tuple(str(item.get(k) or "").lower() for k in ["source_name", "source_url", "doi", "pmid"])
            for item in attributions
            if isinstance(item, dict)
        }
        if key not in existing:
            attributions.append(attr)
            record["source_attributions"] = attributions
            changed = True
    if changed and not record.get("enriched_at"):
        record["enriched_at"] = utc_now()
    return changed


def enrich_literature_records(
    rows: list[dict[str, Any]],
    *,
    max_pubmed_records: int | None,
    max_full_text_records: int | None,
    batch_size: int,
    sleep_seconds: float,
) -> dict[str, Any]:
    by_pmid = {str(row.get("pmid")): row for row in rows if row.get("pmid")}
    missing_abstract_pmids = [
        pmid
        for pmid, row in by_pmid.items()
        if pmid and not _clean(row.get("abstract"))
    ]
    if max_pubmed_records is not None:
        missing_abstract_pmids = missing_abstract_pmids[: max(0, max_pubmed_records)]
    pubmed_changed = 0
    pubmed_seen = 0
    pubmed_errors: list[dict[str, str]] = []
    for batch in _chunks(missing_abstract_pmids, max(1, batch_size)):
        try:
            papers = fetch_pubmed_efetch(",".join(batch))
        except Exception as exc:
            pubmed_errors.append({"ids": ",".join(batch[:5]), "batch_size": str(len(batch)), "error": str(exc)[:300]})
            continue
        pubmed_seen += len(papers)
        for paper in papers:
            pmid = _clean(paper.get("pmid"))
            row = by_pmid.get(pmid)
            if row and _merge_record(row, paper):
                pubmed_changed += 1
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    full_text_candidates = [
        row
        for row in rows
        if row.get("pmcid")
        and (not _clean(row.get("abstract")) or not row.get("context_snippets"))
        and not contains_sop_like_text(" ".join(str(item) for item in row.get("context_snippets") or []))
    ]
    if max_full_text_records is not None:
        full_text_candidates = full_text_candidates[: max(0, max_full_text_records)]
    full_text_changed = 0
    full_text_seen = 0
    full_text_errors: list[dict[str, str]] = []
    for row in full_text_candidates:
        pmcid = _clean(row.get("pmcid"))
        try:
            context = fetch_europe_pmc_full_text_context(pmcid)
        except Exception as exc:
            full_text_errors.append({"pmcid": pmcid, "error": str(exc)[:300]})
            continue
        full_text_seen += 1
        if context and _merge_record(row, {**context, "source_name": "Europe PMC", "doi": row.get("doi"), "pmid": row.get("pmid")}):
            full_text_changed += 1
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    return {
        "pubmed_missing_abstract_candidates": len(missing_abstract_pmids),
        "pubmed_records_seen": pubmed_seen,
        "pubmed_records_changed": pubmed_changed,
        "pubmed_errors": pubmed_errors[:50],
        "full_text_candidates": len(full_text_candidates),
        "full_text_records_seen": full_text_seen,
        "full_text_records_changed": full_text_changed,
        "full_text_errors": full_text_errors[:50],
    }


def _parse_citation_fields(card: dict[str, Any]) -> dict[str, str]:
    citation = _clean(card.get("citation") or card.get("url_or_ref"))
    out: dict[str, str] = {}
    if not card.get("doi"):
        match = DOI_RE.search(citation)
        if match:
            out["doi"] = match.group(0).rstrip(".")
    if not card.get("pmid"):
        match = PMID_URL_RE.search(_clean(card.get("source_url") or ""))
        if match:
            out["pmid"] = match.group(1)
    parts = [part.strip() for part in citation.split("|")]
    if parts and not card.get("paper_title"):
        out["paper_title"] = parts[0]
    if len(parts) >= 2:
        journal_year = parts[1]
        match = YEAR_RE.search(journal_year)
        if match and not card.get("publication_year"):
            out["publication_year"] = match.group(0)
        journal = journal_year.replace(match.group(0), "").strip(" ,") if match else journal_year.strip()
        if journal and not card.get("journal"):
            out["journal"] = journal
    return out


def _literature_match_for_card(card: dict[str, Any], index: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    for key in ["doi", "pmid", "pmcid"]:
        value = _clean(card.get(key)).lower()
        if value and f"{key}:{value}" in index:
            return index[f"{key}:{value}"]
    title = _clean(card.get("paper_title")).lower()
    if title and f"title:{title}" in index:
        return index[f"title:{title}"]
    return None


def _best_formulation_snippet(card: dict[str, Any], lit: dict[str, Any] | None) -> str:
    title = _clean(card.get("paper_title") or (lit or {}).get("title"))
    abstract = _clean((lit or {}).get("abstract"))
    snippet = extract_evidence_snippet(title, abstract)
    if snippet:
        return snippet
    for item in (lit or {}).get("context_snippets") or []:
        text = _clean(item)
        if text and not contains_sop_like_text(text):
            return text[:420]
    return ""


def enrich_formulation_cards(cards: list[dict[str, Any]], literature_rows: list[dict[str, Any]]) -> dict[str, Any]:
    index = _index_literature(literature_rows)
    changed = 0
    matched = 0
    for card in cards:
        if not isinstance(card, dict):
            continue
        for key, value in _parse_citation_fields(card).items():
            if value and not card.get(key):
                card[key] = value
                changed += 1
        lit = _literature_match_for_card(card, index)
        if lit:
            matched += 1
            for card_key, lit_key in [
                ("paper_title", "title"),
                ("journal", "journal"),
                ("publication_year", "year"),
                ("doi", "doi"),
                ("pmid", "pmid"),
                ("pmcid", "pmcid"),
            ]:
                if not card.get(card_key) and lit.get(lit_key):
                    card[card_key] = lit.get(lit_key)
                    changed += 1
            if lit.get("abstract") and not card.get("abstract_available"):
                card["abstract_available"] = True
                changed += 1
            if not card.get("evidence_snippet"):
                snippet = _best_formulation_snippet(card, lit)
                if snippet:
                    card["evidence_snippet"] = snippet
                    changed += 1
            text = " ".join(
                [
                    _clean(card.get("paper_title")),
                    _clean(lit.get("abstract")),
                    " ".join(_clean(item) for item in lit.get("context_snippets") or []),
                ]
            )
            for field, patterns in [
                ("carrier_or_matrix_terms", CARRIER_PATTERNS),
                ("concern_tags", CONCERN_PATTERNS),
                ("effect_tags", EFFECT_PATTERNS),
            ]:
                merged = _unique(list(card.get(field) or []) + _matches(text, patterns), limit=16)
                if merged != list(card.get(field) or []):
                    card[field] = merged
                    changed += 1
            amp_refs = _unique(list(card.get("amp_or_candidate_refs") or []) + extract_amp_refs(text), limit=16)
            if amp_refs != list(card.get("amp_or_candidate_refs") or []):
                card["amp_or_candidate_refs"] = amp_refs
                changed += 1
    return {"matched_to_literature": matched, "field_updates": changed}


def _write_formulation_outputs(cards: list[dict[str, Any]]) -> dict[str, Any]:
    valid_cards: list[FormulationEvidenceCard] = []
    invalid = 0
    for card in cards:
        try:
            valid_cards.append(FormulationEvidenceCard(**card))
        except Exception:
            invalid += 1
    target = default_evidence_path()
    save_evidence_cards(valid_cards, target)
    raw_cards = [card.as_dict() for card in valid_cards]
    matrix = build_formulation_coverage_matrix(raw_cards).as_dict()
    write_json(target.parent / "formulation_coverage_matrix.json", matrix)
    source_counts = Counter(str(card.get("source_name") or "unknown") for card in raw_cards)
    structured_field_coverage = {
        "carrier_or_matrix_terms": sum(1 for card in raw_cards if card.get("carrier_or_matrix_terms")),
        "concern_tags": sum(1 for card in raw_cards if card.get("concern_tags")),
        "effect_tags": sum(1 for card in raw_cards if card.get("effect_tags")),
        "amp_or_candidate_refs": sum(1 for card in raw_cards if card.get("amp_or_candidate_refs")),
        "evidence_snippet": sum(1 for card in raw_cards if card.get("evidence_snippet")),
        "abstract_available": sum(1 for card in raw_cards if card.get("abstract_available")),
        "doi": sum(1 for card in raw_cards if card.get("doi")),
        "pmid": sum(1 for card in raw_cards if card.get("pmid")),
    }
    manifest = {
        "schema": "ampilot_formulation_database_manifest_v1",
        "created_at": utc_now(),
        "evidence_path": str(target),
        "record_count": len(raw_cards),
        "invalid_records_skipped": invalid,
        "source_counts": dict(sorted(source_counts.items())),
        "structured_field_coverage": structured_field_coverage,
        "coverage_summary": matrix.get("summary", {}),
        "status": {
            "path": str(target),
            "exists": target.exists(),
            "record_count": len(raw_cards),
            "source_types": sorted({str(card.get("source_type")) for card in raw_cards}),
            "formulation_types": sorted({str(card.get("formulation_type")) for card in raw_cards}),
        },
        "policy": "high-level formulation evidence only; no executable preparation guidance, operating parameter, or clinical recommendation",
    }
    write_json(target.parent / "formulation_manifest.json", manifest)
    return manifest


def _sqlite_summary(status: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in status.items()
        if key not in {"literature_records", "claim_cards", "issues"}
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich local AMPilot literature/formulation DB for wetlab review and RAG.")
    parser.add_argument("--max-pubmed-records", type=int, default=None, help="Cap missing-abstract PubMed records. Omit for all.")
    parser.add_argument("--max-full-text-records", type=int, default=250, help="Cap PMC fullTextXML records. Omit with -1 for all.")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--sleep-seconds", type=float, default=0.15)
    parser.add_argument("--skip-corpus", action="store_true")
    args = parser.parse_args()

    max_full_text = None if args.max_full_text_records is not None and args.max_full_text_records < 0 else args.max_full_text_records
    root = runtime_root()
    knowledge = root / "knowledge"
    lit_path = knowledge / "literature_records.jsonl"
    claim_path = knowledge / "claim_cards.jsonl"
    manifest_path = knowledge / "literature_metadata_manifest.json"
    formulation_path = default_evidence_path()

    literature_rows = _read_jsonl(lit_path)
    if not literature_rows:
        raise SystemExit(f"No literature rows found at {lit_path}")

    before = {
        "literature_records": len(literature_rows),
        "literature_with_abstract": sum(1 for row in literature_rows if _clean(row.get("abstract"))),
        "literature_with_context_snippets": sum(1 for row in literature_rows if row.get("context_snippets")),
    }
    enrich_summary = enrich_literature_records(
        literature_rows,
        max_pubmed_records=args.max_pubmed_records,
        max_full_text_records=max_full_text,
        batch_size=args.batch_size,
        sleep_seconds=args.sleep_seconds,
    )

    manifest = read_json(manifest_path, default={}) or {}
    manifest["schema"] = manifest.get("schema") or "ampilot_literature_metadata_manifest_v1"
    manifest["created_at"] = manifest.get("created_at") or utc_now()
    manifest["updated_at"] = utc_now()
    manifest["papers"] = literature_rows
    manifest.setdefault("policy", "official API metadata, abstracts, and section-filtered non-operational context only")
    write_json(manifest_path, manifest)

    audit = audit_literature_manifest(manifest_path)
    write_jsonl(lit_path, audit.get("literature_records", []))
    write_jsonl(claim_path, audit.get("claim_cards", []))
    write_json(knowledge / "knowledge_answerability_report.json", audit.get("answerability", {}))
    sqlite_status = build_literature_database(manifest)
    sqlite_summary = _sqlite_summary(sqlite_status)
    literature_rows = audit.get("literature_records", [])

    formulation_summary: dict[str, Any] = {}
    if formulation_path.exists():
        cards = read_json(formulation_path, default=[]) or []
        if isinstance(cards, list):
            formulation_summary = enrich_formulation_cards(cards, literature_rows)
            formulation_summary["manifest"] = _write_formulation_outputs(cards)

    corpus_manifest: dict[str, Any] = {}
    if not args.skip_corpus:
        corpus_manifest = build_amp_knowledge_corpus(include_web=True, include_local=True, refresh=False)

    after = {
        "literature_records": len(literature_rows),
        "literature_with_abstract": sum(1 for row in literature_rows if _clean(row.get("abstract"))),
        "literature_with_context_snippets": sum(1 for row in literature_rows if row.get("context_snippets")),
        "claim_cards": len(audit.get("claim_cards", []) or []),
        "sqlite": sqlite_summary,
        "formulation": formulation_summary,
        "corpus": {
            "documents": corpus_manifest.get("document_count"),
            "chunks": corpus_manifest.get("chunk_count"),
            "rag_eligible_chunks": corpus_manifest.get("rag_eligible_chunk_count"),
            "documents_by_type": corpus_manifest.get("documents_by_type"),
        },
    }
    run_manifest = {
        "schema": "ampilot_literature_enrichment_run_v1",
        "created_at": utc_now(),
        "before": before,
        "enrichment": enrich_summary,
        "after": after,
        "outputs": {
            "literature_manifest": str(manifest_path),
            "literature_records": str(lit_path),
            "claim_cards": str(claim_path),
            "sqlite": sqlite_summary.get("db_path"),
            "formulation": str(formulation_path),
            "corpus": str(root / "knowledge" / "amp_corpus"),
        },
        "policy": "official APIs only; stores metadata, abstracts, and section-filtered non-operational context snippets for review/RAG",
    }
    out_path = root / "data_preparation" / "reports" / f"literature_enrichment_{int(time.time())}.json"
    write_json(out_path, run_manifest)
    print(json.dumps({"run_manifest": str(out_path), **run_manifest}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
