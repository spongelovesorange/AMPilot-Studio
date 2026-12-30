"""Expand formulation evidence from literature metadata and abstracts.

This module intentionally stores non-operational evidence fields only. It does
not store preparation steps, ratios, concentrations, processing times, or
protocol-like snippets.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from amp.data_quality.coverage_matrix import build_formulation_coverage_matrix
from amp.data_quality.validators import contains_sop_like_text, read_json, write_json
from amp.literature.query_matrix import formulation_literature_queries, resolve_literature_sources
from amp.tools.evidence_schema import stable_evidence_id, utc_now
from amp.tools.literature_mcp import search_literature_all

from .normalization import (
    normalize_application_context,
    normalize_environment_context,
    normalize_formulation_type,
    normalize_release,
    unique_strings,
)
from .repository import default_evidence_path, save_evidence_cards
from .schemas import EvidenceLevel, FormulationEvidenceCard, SourceType
from .seed_evidence import curated_formulation_seed_cards


EXTRA_FORMULATION_QUERIES = [
    "antimicrobial peptide formulation reported antimicrobial activity",
    "antimicrobial peptide delivery system reported activity",
    "antimicrobial peptide carrier retained antimicrobial activity",
    "antimicrobial peptide hydrogel reported antimicrobial activity",
    "antimicrobial peptide nanoparticle reported antimicrobial activity",
    "antimicrobial peptide liposome reported antimicrobial activity",
    "antimicrobial peptide wound dressing reported antimicrobial activity",
    "antimicrobial peptide coating reported antibiofilm activity",
    "antimicrobial peptide material surface reported activity",
    "antimicrobial peptide nanofiber reported antimicrobial activity",
    "antimicrobial peptide scaffold reported antimicrobial activity",
    "antimicrobial peptide contact lens coating reported antimicrobial activity",
    "antimicrobial peptide catheter coating reported antibiofilm activity",
    "antimicrobial peptide topical formulation reported activity",
    "antimicrobial peptide food packaging film reported activity",
]


CARRIER_PATTERNS: dict[str, list[str]] = {
    "hydrogel": [r"\bhydrogel\b", r"\bin situ gel\b", r"\bthermosensitive gel\b", r"\bself[- ]healing gel\b"],
    "chitosan": [r"\bchitosan\b"],
    "alginate": [r"\balginate\b"],
    "collagen": [r"\bcollagen\b"],
    "gelatin": [r"\bgelatin\b"],
    "hyaluronic acid": [r"\bhyaluronic acid\b", r"\bhyaluronan\b"],
    "PEG": [r"\bPEG\b", r"\bpolyethylene glycol\b"],
    "PVA": [r"\bPVA\b", r"\bpolyvinyl alcohol\b"],
    "fibrin": [r"\bfibrin\b"],
    "cellulose": [r"\bcellulose\b", r"\bnanocellulose\b"],
    "nanoparticle": [r"\bnanoparticle", r"\bnano[- ]?particle"],
    "PLGA": [r"\bPLGA\b", r"\bpoly\(lactic-co-glycolic acid\)\b"],
    "liposome": [r"\bliposome", r"\bliposomal\b"],
    "solid lipid nanoparticle": [r"\bsolid lipid nanoparticle", r"\bSLN\b"],
    "nanostructured lipid carrier": [r"\bnanostructured lipid carrier", r"\bNLC\b"],
    "polymeric micelle": [r"\bpolymeric micelle", r"\bmicelle"],
    "cyclodextrin": [r"\bcyclodextrin\b"],
    "dendrimer": [r"\bdendrimer\b"],
    "silica nanoparticle": [r"\bsilica nanoparticle", r"\bmesoporous silica\b"],
    "gold nanoparticle": [r"\bgold nanoparticle", r"\bAuNP\b"],
    "silver nanoparticle": [r"\bsilver nanoparticle", r"\bAgNP\b"],
    "graphene oxide": [r"\bgraphene oxide\b"],
    "metal-organic framework": [r"\bmetal[- ]organic framework", r"\bMOF\b"],
    "nanofiber": [r"\bnanofiber", r"\belectrospun"],
    "polymer film": [r"\bpolymer film\b", r"\bfilm\b"],
    "coating": [r"\bcoating\b", r"\bcoated\b", r"\bimmobilized\b", r"\bimmobilised\b"],
    "polydopamine": [r"\bpolydopamine\b"],
    "layer-by-layer": [r"\blayer[- ]by[- ]layer\b"],
    "catheter": [r"\bcatheter\b"],
    "contact lens": [r"\bcontact lens\b"],
    "wound dressing": [r"\bwound dressing\b", r"\bdressing\b"],
    "scaffold": [r"\bscaffold\b"],
    "cream": [r"\bcream\b"],
    "ointment": [r"\bointment\b"],
    "emulsion": [r"\bemulsion\b"],
    "food packaging": [r"\bfood packaging\b", r"\bedible film\b", r"\bactive packaging\b"],
}


CONCERN_PATTERNS: dict[str, list[str]] = {
    "solubility": [r"\bsolubility\b", r"\bsoluble\b"],
    "aggregation": [r"\baggregation\b", r"\baggregate"],
    "salt_context": [r"\bsalt\b", r"\bionic strength\b"],
    "serum_context": [r"\bserum\b", r"\bplasma\b", r"\bprotein binding\b"],
    "protease_context": [r"\bprotease\b", r"\benzymatic degradation\b"],
    "pH_context": [r"\bpH\b", r"\bacidic\b", r"\balkaline\b"],
    "release_profile": [r"\brelease\b", r"\bcontrolled release\b", r"\bsustained release\b"],
    "surface_adsorption": [r"\badsorption\b", r"\bimmobilization\b", r"\bimmobilisation\b", r"\bsurface\b"],
    "matrix_binding": [r"\bmatrix\b", r"\bbinding\b", r"\bscaffold\b", r"\bhydrogel\b"],
    "carrier_compatibility": [r"\bcarrier\b", r"\bencapsulation\b", r"\bnanocarrier\b", r"\bliposome\b"],
    "toxicity_context": [r"\btoxicity\b", r"\btolerance\b", r"\bbiocompatib"],
    "hemolysis_context": [r"\bhemolysis\b", r"\bhaemolysis\b", r"\bhemolytic\b", r"\bhaemolytic\b"],
    "cytotoxicity_context": [r"\bcytotoxicity\b", r"\bcytotoxic\b"],
    "stability_context": [r"\bstability\b", r"\bstable\b", r"\bdegradation\b"],
    "bioavailability_or_local_exposure": [r"\bbioavailability\b", r"\blocal delivery\b", r"\blocal exposure\b"],
    "biofilm_context": [r"\bbiofilm\b", r"\bantibiofilm\b"],
}


EFFECT_PATTERNS: dict[str, list[str]] = {
    "reported_activity": [r"\bantimicrobial activity\b", r"\bactivity against\b", r"\binhibitory activity\b"],
    "retained_activity": [r"\bretain(?:ed|s)? activity\b", r"\bpreserv(?:ed|es) activity\b"],
    "activity_after_formulation": [r"\bformulat(?:ed|ion).{0,80}\bactivity\b", r"\bcarrier.{0,80}\bactivity\b"],
    "reported_antibiofilm": [r"\bantibiofilm\b", r"\bbiofilm inhibition\b"],
    "reported_stability": [r"\bstability\b", r"\bdegradation\b", r"\bprotease\b"],
    "reported_release": [r"\brelease\b", r"\bsustained release\b", r"\bcontrolled release\b"],
    "reported_toxicity_context": [r"\btoxicity\b", r"\bcytotoxicity\b", r"\bhemolysis\b", r"\bbiocompatib"],
}


AMP_NAME_PATTERNS = [
    r"\bLL[- ]?37\b",
    r"\bIDR[- ]?1018\b",
    r"\bnisin\b",
    r"\bmelittin\b",
    r"\bpexiganan\b",
    r"\bomiganan\b",
    r"\bbrilacidin\b",
    r"\btemporin[- ]?[A-Za-z0-9]*\b",
    r"\bmagainin[- ]?[A-Za-z0-9]*\b",
    r"\bcecropin[- ]?[A-Za-z0-9]*\b",
    r"\bdefensin[- ]?[A-Za-z0-9]*\b",
    r"\bcathelicidin[- ]?[A-Za-z0-9]*\b",
    r"\blactoferricin\b",
    r"\bindolicidin\b",
    r"\bprotegrin[- ]?[A-Za-z0-9]*\b",
    r"\btachyplesin[- ]?[A-Za-z0-9]*\b",
    r"\bgramicidin\b",
    r"\bpolymyxin\b",
    r"\bcolistin\b",
    r"\bbacitracin\b",
    r"\bthanatin\b",
    r"\bpiscidin[- ]?[A-Za-z0-9]*\b",
    r"\bbuforin[- ]?[A-Za-z0-9]*\b",
    r"\bPGLa\b",
]


MEASUREMENT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%?\s*\(?\s*)?(?:wt\s*%|w/v|v/v|mol\s*%|mg/ml|ug/ml|µg/ml|μg/ml|ng/ml|mg/l|mm|um|µm|μm|%|hours?|hrs?|minutes?|mins?|s|°c|c)(?=\s|[,.;:)\]]|$)",
    flags=re.I,
)
RATIO_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[:/]\s*\d+(?:\.\d+)?\b")
TEMPERATURE_RE = re.compile(r"\b\d+(?:\.\d+)?\s*(?:degree|degrees|°)\s*[CF]\b", flags=re.I)


def _dedupe(values: Iterable[str]) -> list[str]:
    return unique_strings([str(value or "").strip() for value in values])


def _matches(text: str, patterns: dict[str, list[str]]) -> list[str]:
    out: list[str] = []
    for label, pats in patterns.items():
        if any(re.search(pattern, text, flags=re.I) for pattern in pats):
            out.append(label)
    return out


def _split_sentences(text: str) -> list[str]:
    compact = re.sub(r"\s+", " ", str(text or "")).strip()
    if not compact:
        return []
    return [item.strip() for item in re.split(r"(?<=[.!?])\s+", compact) if item.strip()]


def _sanitize_snippet(sentence: str) -> str:
    text = re.sub(r"\s+", " ", str(sentence or "")).strip()
    text = MEASUREMENT_RE.sub("[redacted measurement]", text)
    text = RATIO_RE.sub("[redacted ratio]", text)
    text = TEMPERATURE_RE.sub("[redacted temperature]", text)
    text = re.sub(r"\bguaranteed\b", "[certainty wording redacted]", text, flags=re.I)
    text = re.sub(r"\bproven safe\b", "[certainty wording redacted]", text, flags=re.I)
    text = re.sub(r"\bvalidated active\b", "[certainty wording redacted]", text, flags=re.I)
    text = re.sub(r"\bbest formulation\b", "[certainty wording redacted]", text, flags=re.I)
    text = re.sub(r"\b(?:incubat(?:e|ed|ion)|steriliz(?:e|ed|ation)|autoclave(?:d)?)\b", "[redacted procedure]", text, flags=re.I)
    text = text[:420].strip()
    if contains_sop_like_text(text):
        return ""
    return text


def extract_amp_refs(text: str) -> list[str]:
    hits: list[str] = []
    for pattern in AMP_NAME_PATTERNS:
        hits.extend(match.group(0).strip() for match in re.finditer(pattern, text, flags=re.I))
    if re.search(r"\bantimicrobial peptide[s]?\b", text, flags=re.I):
        hits.append("antimicrobial peptide")
    if re.search(r"\bhost defense peptide[s]?\b", text, flags=re.I):
        hits.append("host defense peptide")
    return _dedupe(hits)[:12]


def extract_evidence_snippet(title: str, abstract: str) -> str:
    sentences = _split_sentences(abstract) or _split_sentences(title)
    scored: list[tuple[int, str]] = []
    for sentence in sentences:
        lower = sentence.lower()
        score = 0
        score += 2 if ("antimicrobial peptide" in lower or re.search(r"\bamp[s]?\b", lower)) else 0
        score += 2 if _matches(sentence, CARRIER_PATTERNS) else 0
        score += 1 if _matches(sentence, CONCERN_PATTERNS) else 0
        score += 1 if _matches(sentence, EFFECT_PATTERNS) else 0
        if score:
            scored.append((score, sentence))
    for _, sentence in sorted(scored, key=lambda item: item[0], reverse=True):
        snippet = _sanitize_snippet(sentence)
        if snippet:
            return snippet
    return ""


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


def _paper_key(paper: dict[str, Any]) -> str:
    for key in ("doi", "pmid", "pmcid", "url", "title"):
        value = str(paper.get(key) or "").strip().lower()
        if value:
            return f"{key}:{value}"
    return stable_evidence_id("FORMPAPER", json.dumps(paper, sort_keys=True, ensure_ascii=False))


def _source_url(paper: dict[str, Any]) -> str:
    url = str(paper.get("source_url") or paper.get("url") or "").strip()
    pmid = str(paper.get("pmid") or "").strip()
    doi = str(paper.get("doi") or "").strip()
    if not url and pmid:
        return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    if not url and doi:
        return f"https://doi.org/{doi}"
    return url


def is_formulation_relevant(paper: dict[str, Any], query: str = "") -> bool:
    title = str(paper.get("title") or "")
    abstract = str(paper.get("abstract") or "")
    text = f"{query} {title} {abstract}"
    if not re.search(r"\b(antimicrobial peptide|host defense peptide|AMPs?|peptide antibiotic)\b", text, flags=re.I):
        return False
    return bool(
        _matches(text, CARRIER_PATTERNS)
        or _matches(text, CONCERN_PATTERNS)
        or re.search(r"\b(formulation|delivery|carrier|matrix|coating|dressing|hydrogel|nanoparticle|liposome)\b", text, flags=re.I)
    )


def expanded_card_from_paper(paper: dict[str, Any], query: str) -> FormulationEvidenceCard | None:
    title = str(paper.get("title") or "").strip()
    if not title or not is_formulation_relevant(paper, query):
        return None
    abstract = str(paper.get("abstract") or "").strip()
    text = f"{query} {title} {abstract}"
    formulation_type = normalize_formulation_type(text)
    carrier_terms = _matches(text, CARRIER_PATTERNS)
    concern_tags = _matches(text, CONCERN_PATTERNS)
    effect_tags = _matches(text, EFFECT_PATTERNS)
    amp_refs = extract_amp_refs(text)
    app_context = normalize_application_context(text)
    env_context = normalize_environment_context(text)
    release = normalize_release(text)
    snippet = extract_evidence_snippet(title, abstract)
    source_name = str(paper.get("source_name") or paper.get("source") or "literature_metadata")
    url = _source_url(paper)
    doi = str(paper.get("doi") or "").strip()
    pmid = str(paper.get("pmid") or "").strip()
    reviewish = bool(re.search(r"\b(review|systematic review|meta-analysis|perspective)\b", title, flags=re.I))
    carrier_text = ", ".join(carrier_terms[:5]) if carrier_terms else str(formulation_type)
    concern_text = ", ".join(concern_tags[:5]) if concern_tags else "formulation context"
    effect_text = ", ".join(effect_tags[:4]) if effect_tags else "reported formulation-relevant outcome context"
    claim = (
        f"Literature metadata/abstract links AMP formulation context ({carrier_text}) "
        f"with {concern_text} and {effect_text}; use as non-operational evidence for review."
    )
    assay_context_parts = [
        f"formulation_type={getattr(formulation_type, 'value', formulation_type)}",
        f"application_context={getattr(app_context, 'value', app_context)}",
        f"release_context={getattr(release, 'value', release)}",
        "metadata/abstract only",
        "non-executable review context",
    ]
    if contains_sop_like_text(claim):
        return None
    return FormulationEvidenceCard(
        evidence_id=stable_evidence_id("FORM-LITX", source_name, doi, pmid, title, carrier_text, concern_text),
        claim=claim,
        source_type=SourceType.LITERATURE,
        source_name=source_name,
        source_url=url,
        license=str(paper.get("license") or "metadata_only"),
        retrieved_at=str(paper.get("retrieved_at") or utc_now()),
        provenance=str(paper.get("provenance") or f"{source_name} metadata API via AMP formulation expander"),
        formulation_type=formulation_type,
        amp_or_candidate_refs=amp_refs,
        carrier_or_matrix_terms=carrier_terms,
        application_contexts=[str(getattr(app_context, "value", app_context))],
        environment_contexts=[str(getattr(item, "value", item)) for item in env_context],
        concern_tags=concern_tags,
        effect_tags=effect_tags,
        evidence_snippet=snippet,
        paper_title=title,
        journal=str(paper.get("journal") or ""),
        publication_year=str(paper.get("year") or ""),
        doi=doi,
        pmid=pmid,
        pmcid=str(paper.get("pmcid") or ""),
        source_query=query,
        abstract_available=bool(abstract),
        evidence_level=EvidenceLevel.REVIEW if reviewish else EvidenceLevel.PRIMARY_REPORT,
        assay_context="; ".join(assay_context_parts),
        limitation="Metadata/abstract-derived evidence only; no executable preparation guidance, operating parameter, or compatibility guarantee.",
        use_in_decision="Use to prioritize human formulation review questions and evidence retrieval; do not treat as executable guidance.",
        citation=_safe_citation(paper),
        url_or_ref=url or doi or pmid or source_name,
    )


def _load_existing_cards(path: Path) -> list[FormulationEvidenceCard]:
    rows = read_json(path, default=[]) or []
    if not isinstance(rows, list):
        rows = []
    cards: list[FormulationEvidenceCard] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            cards.append(FormulationEvidenceCard(**row))
        except Exception:
            continue
    if cards:
        return cards
    return curated_formulation_seed_cards()


def _merge_card(existing: FormulationEvidenceCard, incoming: FormulationEvidenceCard) -> FormulationEvidenceCard:
    row = existing.as_dict()
    inc = incoming.as_dict()
    for key in [
        "carrier_or_matrix_terms",
        "application_contexts",
        "environment_contexts",
        "concern_tags",
        "effect_tags",
        "amp_or_candidate_refs",
    ]:
        row[key] = _dedupe(list(row.get(key) or []) + list(inc.get(key) or []))
    for key in [
        "evidence_snippet",
        "paper_title",
        "journal",
        "publication_year",
        "doi",
        "pmid",
        "pmcid",
        "source_query",
    ]:
        if not row.get(key) and inc.get(key):
            row[key] = inc.get(key)
    row["abstract_available"] = bool(row.get("abstract_available") or inc.get("abstract_available"))
    return FormulationEvidenceCard(**row)


def _query_list(query_budget: int | None = None, query_offset: int = 0) -> list[str]:
    queries = formulation_literature_queries(budget=None) + EXTRA_FORMULATION_QUERIES
    deduped: list[str] = []
    seen: set[str] = set()
    for query in queries:
        clean = " ".join(str(query or "").split())
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            deduped.append(clean)
    offset = max(0, int(query_offset or 0))
    sliced = deduped[offset:]
    if query_budget is not None and int(query_budget or 0) > 0:
        return sliced[: max(1, int(query_budget))]
    return sliced


def expand_formulation_database(
    *,
    evidence_path: str | Path | None = None,
    literature_max_results: int = 30,
    literature_sources: list[str] | None = None,
    literature_query_budget: int | None = None,
    literature_query_offset: int = 0,
    sleep_seconds: float = 0.2,
) -> dict[str, Any]:
    target = Path(evidence_path) if evidence_path else default_evidence_path()
    existing_cards = _load_existing_cards(target)
    cards_by_id = {card.evidence_id: card for card in existing_cards}
    papers_by_key: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    query_stats: list[dict[str, Any]] = []
    source_counts: Counter[str] = Counter()
    sources = resolve_literature_sources(literature_sources, default="fast")
    queries = _query_list(literature_query_budget, literature_query_offset)

    for index, query in enumerate(queries, start=1):
        try:
            result = search_literature_all(query, max_results=literature_max_results, sources=sources)
            result_errors = [item for item in result.get("errors", []) or [] if isinstance(item, dict)]
            for item in result_errors:
                errors.append({"query": query, **item})
            papers = [paper for paper in result.get("papers", []) or [] if isinstance(paper, dict)]
            added = 0
            for paper in papers:
                key = _paper_key(paper)
                if key:
                    papers_by_key[key] = paper
                card = expanded_card_from_paper(paper, query)
                if card is None:
                    continue
                source_counts[str(card.source_name)] += 1
                if card.evidence_id in cards_by_id:
                    cards_by_id[card.evidence_id] = _merge_card(cards_by_id[card.evidence_id], card)
                    continue
                cards_by_id[card.evidence_id] = card
                added += 1
            query_stats.append(
                {
                    "query": query,
                    "papers_seen": len(papers),
                    "cards_added": added,
                    "error_count": len(result_errors),
                    "index": index,
                }
            )
        except Exception as exc:
            errors.append({"query": query, "error": str(exc)[:500]})
            query_stats.append({"query": query, "papers_seen": 0, "cards_added": 0, "error_count": 1, "index": index})
        if sleep_seconds > 0 and index < len(queries):
            time.sleep(float(sleep_seconds))

    cards = list(cards_by_id.values())
    save_evidence_cards(cards, target)
    raw_cards = [card.as_dict() for card in cards]
    matrix = build_formulation_coverage_matrix(raw_cards).as_dict()
    write_json(target.parent / "formulation_coverage_matrix.json", matrix)
    source_counts_all = Counter(str(card.source_name) for card in cards)
    formulation_type_counts = Counter(str(card.formulation_type) for card in cards)
    structured_field_coverage = {
        "carrier_or_matrix_terms": sum(1 for card in cards if card.carrier_or_matrix_terms),
        "concern_tags": sum(1 for card in cards if card.concern_tags),
        "effect_tags": sum(1 for card in cards if card.effect_tags),
        "amp_or_candidate_refs": sum(1 for card in cards if card.amp_or_candidate_refs),
        "evidence_snippet": sum(1 for card in cards if card.evidence_snippet),
        "abstract_available": sum(1 for card in cards if card.abstract_available),
        "doi": sum(1 for card in cards if card.doi),
        "pmid": sum(1 for card in cards if card.pmid),
    }
    manifest = {
        "schema": "ampilot_formulation_expansion_manifest_v1",
        "created_at": utc_now(),
        "evidence_path": str(target),
        "record_count": len(cards),
        "pre_existing_record_count": len(existing_cards),
        "new_or_merged_record_count": max(0, len(cards) - len(existing_cards)),
        "paper_count": len(papers_by_key),
        "query_count": len(queries),
        "query_offset": max(0, int(literature_query_offset or 0)),
        "queries": queries,
        "query_stats": query_stats,
        "sources": sources,
        "source_counts": dict(sorted(source_counts.items())),
        "coverage_summary": matrix.get("summary", {}),
        "errors": errors,
        "policy": "metadata and abstract only; no formulation recipe, SOP, operating parameter, or clinical recommendation",
    }
    write_json(target.parent / "formulation_expansion_manifest.json", manifest)
    with (target.parent / "formulation_expansion_runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n")
    # Keep the legacy manifest filename current for the UI and reports.
    legacy_manifest = {
        "schema": "ampilot_formulation_database_manifest_v1",
        "created_at": utc_now(),
        "evidence_path": str(target),
        "record_count": len(cards),
        "source_counts": dict(sorted(source_counts_all.items())),
        "formulation_type_counts": dict(sorted(formulation_type_counts.items())),
        "structured_field_coverage": structured_field_coverage,
        "coverage_summary": matrix.get("summary", {}),
        "last_expansion_run": manifest,
        "status": {
        "path": str(target),
        "exists": target.exists(),
        "record_count": len(cards),
        "source_types": sorted({str(card.source_type) for card in cards}),
        "formulation_types": sorted({str(card.formulation_type) for card in cards}),
        },
        "policy": "high-level formulation evidence only; no executable preparation guidance, operating parameter, or clinical recommendation",
    }
    write_json(target.parent / "formulation_manifest.json", legacy_manifest)
    return manifest
