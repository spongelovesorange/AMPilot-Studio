from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .schemas import ClaimCard, DataQualityIssue, DataQualitySeverity, LiteratureRecord, QAAnswerabilityReport
from .validators import (
    contains_sequence_edit_strategy,
    issue,
    read_json,
    stable_id,
    validate_claim_card,
)


def _norm(value: Any) -> str:
    return str(value or "").strip()


def _unique_strings(values: list[Any], limit: int | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        key = text.lower()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
        if limit is not None and len(out) >= limit:
            break
    return out


def _normalized_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _paper_key(paper: dict[str, Any]) -> str:
    for key in ["doi", "pmid", "pmcid"]:
        value = _norm(paper.get(key)).lower()
        if value:
            return f"{key}:{value}"
    title = _normalized_title(_norm(paper.get("title")))
    year = _norm(paper.get("year"))
    if title:
        return f"title_year:{title[:160]}:{year}"
    return stable_id("paper", paper)


def _citation(paper: dict[str, Any]) -> str:
    title = _norm(paper.get("title"))
    journal = _norm(paper.get("journal"))
    year = _norm(paper.get("year"))
    doi = _norm(paper.get("doi"))
    pmid = _norm(paper.get("pmid"))
    parts = [part for part in [title, ", ".join(part for part in [journal, year] if part)] if part]
    if doi:
        parts.append(f"doi:{doi}")
    elif pmid:
        parts.append(f"PMID:{pmid}")
    return " | ".join(parts)


def _paper_attributions(paper: dict[str, Any], manifest: dict[str, Any]) -> list[dict[str, Any]]:
    attributions: list[dict[str, Any]] = []
    for source in paper.get("source_attributions", []) or []:
        if isinstance(source, dict):
            attribution = {
                "source_name": source.get("source_name") or source.get("source") or "literature_metadata",
                "source_url": source.get("source_url") or source.get("url") or "",
                "license": source.get("license") or "metadata_only",
                "retrieved_at": source.get("retrieved_at") or manifest.get("created_at") or "",
                "provenance": source.get("provenance") or "literature metadata manifest",
                "doi": source.get("doi") or paper.get("doi") or "",
                "pmid": source.get("pmid") or paper.get("pmid") or "",
                "pmcid": source.get("pmcid") or paper.get("pmcid") or "",
            }
            if source.get("metadata"):
                attribution["metadata"] = source.get("metadata")
            attributions.append(attribution)
    attributions.append(
        {
            "source_name": paper.get("source_name") or paper.get("source") or "literature_metadata",
            "source_url": paper.get("source_url") or paper.get("url") or "",
            "license": paper.get("license") or "metadata_only",
            "retrieved_at": paper.get("retrieved_at") or manifest.get("created_at") or "",
            "provenance": paper.get("provenance") or "literature metadata manifest",
            "doi": paper.get("doi") or "",
            "pmid": paper.get("pmid") or "",
            "pmcid": paper.get("pmcid") or "",
        }
    )
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for source in attributions:
        key = (
            str(source.get("source_name") or "").lower(),
            str(source.get("source_url") or "").lower(),
            str(source.get("doi") or "").lower(),
            str(source.get("pmid") or "").lower(),
        )
        if key not in seen:
            seen.add(key)
            deduped.append(source)
    return deduped


def normalize_literature_records(manifest: dict[str, Any]) -> list[LiteratureRecord]:
    merged: dict[str, dict[str, Any]] = {}
    for paper in manifest.get("papers", []) or []:
        if not isinstance(paper, dict):
            continue
        key = _paper_key(paper)
        if key not in merged:
            merged[key] = dict(paper)
            merged[key]["_source_attributions"] = []
        else:
            current = merged[key]
            for field in [
                "title",
                "doi",
                "pmid",
                "pmcid",
                "year",
                "journal",
                "abstract",
                "license",
                "retrieved_at",
                "provenance",
                "publication_type",
                "first_publication_date",
                "abstract_source",
                "context_source",
                "enrichment_status",
                "enriched_at",
            ]:
                if field == "abstract" and len(_norm(paper.get(field))) > len(_norm(current.get(field))):
                    current[field] = paper.get(field)
                elif not current.get(field) and paper.get(field):
                    current[field] = paper.get(field)
            for field in ["authors", "context_snippets"]:
                current[field] = _unique_strings(list(current.get(field) or []) + list(paper.get(field) or []))
            for field in ["is_open_access", "has_full_text", "has_pdf"]:
                current[field] = bool(current.get(field) or paper.get(field))
        merged[key]["_source_attributions"].extend(_paper_attributions(paper, manifest))
    records: list[LiteratureRecord] = []
    for paper in merged.values():
        deduped_attributions: list[dict[str, Any]] = []
        seen_attributions: set[tuple[str, str, str, str]] = set()
        for source in paper.get("_source_attributions", []):
            key = (
                str(source.get("source_name") or "").lower(),
                str(source.get("source_url") or "").lower(),
                str(source.get("doi") or "").lower(),
                str(source.get("pmid") or "").lower(),
            )
            if key not in seen_attributions:
                seen_attributions.add(key)
                deduped_attributions.append(source)
        records.append(
            LiteratureRecord(
                literature_id=stable_id("lit", paper.get("doi"), paper.get("pmid"), paper.get("pmcid"), paper.get("title")),
                title=_norm(paper.get("title")),
                authors=_unique_strings(list(paper.get("authors") or [])),
                doi=_norm(paper.get("doi")),
                pmid=_norm(paper.get("pmid")),
                pmcid=_norm(paper.get("pmcid")),
                crossref_id=_norm(paper.get("doi")) if str(paper.get("source_name", "")).lower() == "crossref" else "",
                europe_pmc_id=_norm(paper.get("pmcid") or paper.get("pmid")) if "europe" in str(paper.get("source_name", "")).lower() else "",
                year=_norm(paper.get("year")),
                journal=_norm(paper.get("journal")),
                publication_type=_norm(paper.get("publication_type")),
                first_publication_date=_norm(paper.get("first_publication_date")),
                abstract=_norm(paper.get("abstract")),
                abstract_source=_norm(paper.get("abstract_source")),
                context_snippets=_unique_strings(list(paper.get("context_snippets") or [])),
                context_source=_norm(paper.get("context_source")),
                citation=_citation(paper),
                source_attributions=deduped_attributions,
                license=_norm(paper.get("license")) or "metadata_only",
                is_open_access=bool(paper.get("is_open_access")),
                has_full_text=bool(paper.get("has_full_text")),
                has_pdf=bool(paper.get("has_pdf")),
                enrichment_status=_norm(paper.get("enrichment_status")) or ("abstract_available" if paper.get("abstract") else "metadata_only"),
                enriched_at=_norm(paper.get("enriched_at")),
                retrieved_at=_norm(paper.get("retrieved_at")) or _norm(manifest.get("created_at")),
                provenance=_norm(paper.get("provenance")) or "literature metadata normalization",
            )
        )
    records.sort(key=lambda row: (row.year, row.title), reverse=True)
    return records


def _claim_template(record: LiteratureRecord) -> tuple[str, str, str, str, str] | None:
    text = f"{record.title} {record.abstract} {' '.join(record.context_snippets)}".lower()
    if contains_sequence_edit_strategy(text):
        return None
    if any(term in text for term in ["hydrogel", "wound dressing", "coating", "liposome", "nanoparticle", "formulation", "delivery"]):
        subject = "formulation"
        subject_ref = "formulation_context"
        predicate = "may_affect"
        obj = "release_stability_or_apparent_activity"
        claim = f"Literature metadata discusses AMP formulation or delivery context: {record.title[:220]}"
        return subject, subject_ref, predicate, obj, claim
    if any(term in text for term in ["serum", "salt", "protease", "stability", "aggregation", "solubility"]):
        subject = "stability_context"
        subject_ref = "environment_context"
        predicate = "may_affect"
        obj = "reported_amp_interpretation"
        claim = f"Literature metadata discusses AMP stability or assay-context caveats: {record.title[:220]}"
        return subject, subject_ref, predicate, obj, claim
    if any(term in text for term in ["review", "database", "metadata", "benchmark"]):
        subject = "knowledge_base"
        subject_ref = "amp_literature"
        predicate = "provides_context_for"
        obj = "human_review"
        claim = f"Literature metadata provides review or database context relevant to AMP evidence curation: {record.title[:220]}"
        return subject, subject_ref, predicate, obj, claim
    return None


def extract_claim_cards(records: list[LiteratureRecord], manifest: dict[str, Any] | None = None) -> tuple[list[ClaimCard], list[DataQualityIssue]]:
    issues: list[DataQualityIssue] = []
    cards: list[ClaimCard] = []
    for record in records:
        if not record.title and not (record.doi or record.pmid or record.pmcid):
            issues.append(issue("knowledge", DataQualitySeverity.BLOCKER, "Literature record has no title and no DOI/PMID/PMCID", record_id=record.literature_id))
            continue
        template = _claim_template(record)
        if template is None:
            if contains_sequence_edit_strategy(f"{record.title} {record.abstract}"):
                issues.append(
                    issue(
                        "knowledge",
                        DataQualitySeverity.WARNING,
                        "Metadata appears to describe sequence-edit or activity-improvement strategy; excluded from ClaimCards pending human review",
                        record_id=record.literature_id,
                    )
                )
            continue
        subject, subject_ref, predicate, obj, claim_text = template
        first_source = record.source_attributions[0] if record.source_attributions else {}
        card = ClaimCard(
            claim_id=stable_id("claim", record.literature_id, subject, predicate, obj),
            claim_text=claim_text,
            subject_type=subject,
            subject_ref=subject_ref,
            predicate=predicate,
            object=obj,
            source_name=_norm(first_source.get("source_name")) or "literature_metadata",
            source_url=_norm(first_source.get("source_url")) or _norm(record.doi and f"https://doi.org/{record.doi}"),
            citation=record.citation or record.title,
            reported_context="metadata/abstract-level context only; not a measured-source assertion for a user candidate",
            limitations=[
                "Context-bound literature metadata or abstract claim.",
                "Not validated for a user candidate.",
                "Not a protocol, recipe, or formulation recommendation.",
            ],
            conflict_status="not_assessed",
        )
        card_issues = validate_claim_card(card)
        issues.extend(card_issues)
        if not any(item.severity == DataQualitySeverity.BLOCKER for item in card_issues):
            cards.append(card)
    return cards, issues


def answerability_report(records: list[LiteratureRecord], claim_cards: list[ClaimCard], issues: list[DataQualityIssue]) -> QAAnswerabilityReport:
    sources = {
        source.get("source_name")
        for record in records
        for source in record.source_attributions
        if source.get("source_name")
    }
    conflict_count = sum(1 for item in issues if "conflict" in item.message.lower())
    source_diversity = min(len(sources) / 3.0, 1.0)
    claim_coverage = min(len(claim_cards) / max(len(records), 1), 1.0)
    directness = 0.85 if claim_cards else 0.0
    score = round((0.4 * claim_coverage) + (0.25 * source_diversity) + (0.25 * directness) + (0.1 if conflict_count == 0 else 0.0), 4)
    interpretation = "No ClaimCard means no factual answer."
    if score >= 0.75:
        interpretation = "High confidence to summarize general caveats; low confidence to apply to any specific candidate."
    elif score > 0:
        interpretation = "Limited answerability: summarize only source-backed caveats and show limitations."
    return QAAnswerabilityReport(
        claim_card_count=len(claim_cards),
        literature_record_count=len(records),
        source_count=len(sources),
        conflict_count=conflict_count,
        answerability_score=score,
        interpretation=interpretation,
        rules=[
            "No ClaimCard -> no factual answer.",
            "No source -> no claim.",
            "No measured source -> no validated activity.",
            "No formulation evidence -> formulation unknown.",
            "Conflicts and limitations must be shown.",
        ],
    )


def audit_literature_manifest(manifest_path: str | Path) -> dict[str, Any]:
    manifest = read_json(manifest_path, default={}) or {}
    records = normalize_literature_records(manifest)
    claim_cards, issues = extract_claim_cards(records, manifest)
    answerability = answerability_report(records, claim_cards, issues)
    return {
        "schema": "ampilot_literature_audit_v1",
        "manifest_path": str(manifest_path),
        "literature_records": [row.as_dict() for row in records],
        "claim_cards": [row.as_dict() for row in claim_cards],
        "answerability": answerability.as_dict(),
        "dedup": {
            "input_papers": len(manifest.get("papers", []) or []),
            "deduplicated_records": len(records),
            "dedup_rule": "doi -> pmid -> pmcid -> normalized title + year",
        },
        "issues": [row.as_dict() for row in issues],
        "hard_failures": [row.as_dict() for row in issues if row.severity == DataQualitySeverity.BLOCKER],
    }
