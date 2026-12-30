"""Official literature API clients and AMP claim extraction.

The functions in this module retrieve metadata and abstracts only. They do not
scrape publisher pages or produce operational wet-lab instructions.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import requests

from runtime.safety_policy import evaluate_text_for_external_tool
from runtime.project_paths import runtime_root
from amp.data_quality.validators import contains_sop_like_text
from .evidence_schema import (
    audit_evidence_records,
    extract_target_hint,
    normalize_evidence_record,
    public_evidence_record,
    stable_evidence_id,
    utc_now,
)


CACHE_DIR = runtime_root() / "cache" / "literature"
DEFAULT_TIMEOUT = float(os.getenv("AEGIS_LITERATURE_TIMEOUT", "12") or "12")
CACHE_TTL_SECONDS = float(os.getenv("AEGIS_LITERATURE_CACHE_TTL", "86400") or "86400")
EMAIL = os.getenv("NCBI_EMAIL", os.getenv("AEGIS_NCBI_EMAIL", "aegis-amp@example.local"))
TOOL = os.getenv("NCBI_TOOL", "aegis_amp_studio")


def _cache_key(prefix: str, payload: dict[str, Any]) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / f"{prefix}_{digest}.json"


# NCBI allows three E-utilities requests per second without an API key, ten with one,
# and answers a burst with an error or an empty result rather than a queue. A single
# paper search is already an esearch plus an efetch, an empty title/abstract search
# adds a second esearch, and an agent runs several searches in a row -- which is how a
# live turn logged "0 papers" for a query that returns 21 when asked directly, and a
# "service could not be reached" beside it. Spacing the calls costs a fraction of a
# second and turns those silent zeros back into results.
_NCBI_LOCK = threading.Lock()
_NCBI_LAST = 0.0


def _ncbi_url(url: str) -> str:
    """Attach the API key when the deployment has one; it raises the rate limit."""
    key = os.getenv("NCBI_API_KEY", "").strip()
    return url + ("&api_key=" + quote_plus(key) if key and "ncbi.nlm.nih.gov" in url else "")


def _throttle(url: str) -> None:
    if "ncbi.nlm.nih.gov" not in url:
        return
    spacing = 0.11 if os.getenv("NCBI_API_KEY", "").strip() else 0.36
    global _NCBI_LAST
    with _NCBI_LOCK:
        wait = _NCBI_LAST + spacing - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _NCBI_LAST = time.monotonic()


def _fetch(url: str):
    """One polite GET, retried once when the service asks us to slow down."""
    for attempt in range(2):
        _throttle(url)
        response = requests.get(_ncbi_url(url), timeout=DEFAULT_TIMEOUT,
                                headers={"User-Agent": "Aegis-AMP-Studio/1.0"})
        if response.status_code in {429, 500, 502, 503} and attempt == 0:
            time.sleep(1.0)
            continue
        response.raise_for_status()
        return response
    response.raise_for_status()
    return response


def _get_json(url: str, *, cache_prefix: str, cache_payload: dict[str, Any]) -> dict[str, Any]:
    path = _cache_key(cache_prefix, cache_payload)
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_SECONDS:
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            cached["cache_hit"] = True
            return cached
        except Exception:
            pass
    response = _fetch(url)
    payload = response.json()
    payload["retrieved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    payload["cache_hit"] = False
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def _get_text(url: str, *, cache_prefix: str, cache_payload: dict[str, Any]) -> dict[str, Any]:
    path = _cache_key(cache_prefix, cache_payload).with_suffix(".txt")
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_SECONDS:
        try:
            meta_path=path.with_suffix(".json")
            metadata=json.loads(meta_path.read_text()) if meta_path.exists() else {}
            return {"text": path.read_text(encoding="utf-8"), "retrieved_at": metadata.get("retrieved_at", ""), "cache_hit": True}
        except Exception:
            pass
    response = _fetch(url)
    retrieved_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    text = response.text
    path.write_text(text, encoding="utf-8")
    meta = path.with_suffix(".json")
    meta.write_text(json.dumps({"retrieved_at": retrieved_at, "url": url}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"text": text, "retrieved_at": retrieved_at, "cache_hit": False}


def _first_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return re.sub(r"\s+", " ", "".join(element.itertext())).strip()


def _local_name(tag: str) -> str:
    return str(tag or "").rsplit("}", 1)[-1].lower()


def _iter_local(element: ET.Element | None, *names: str) -> list[ET.Element]:
    if element is None:
        return []
    wanted = {name.lower() for name in names}
    return [node for node in element.iter() if _local_name(node.tag) in wanted]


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


def _article_id(article: ET.Element, id_type: str) -> str:
    for node in article.findall(".//ArticleId"):
        if str(node.attrib.get("IdType") or "").lower() == id_type.lower():
            return str(node.text or "").strip()
    return ""


def _pubmed_authors(article: ET.Element) -> list[str]:
    authors: list[str] = []
    for author in article.findall(".//AuthorList/Author"):
        collective = _first_text(author.find("CollectiveName"))
        if collective:
            authors.append(collective)
            continue
        last = _first_text(author.find("LastName"))
        fore = _first_text(author.find("ForeName"))
        initials = _first_text(author.find("Initials"))
        name = ", ".join(part for part in [last, fore or initials] if part)
        if name:
            authors.append(name)
    return _unique_strings(authors, limit=30)


def _pubmed_publication_types(article: ET.Element) -> str:
    return "; ".join(_unique_strings([_first_text(node) for node in article.findall(".//PublicationTypeList/PublicationType")], limit=12))


def _paper_key(paper: dict[str, Any]) -> str:
    for key in ("doi", "pmid", "pmcid", "url", "title"):
        value = str(paper.get(key) or "").strip().lower()
        if value:
            return f"{key}:{value}"
    return stable_evidence_id("PAPER", json.dumps(paper, sort_keys=True, ensure_ascii=False))


def _source_attribution(paper: dict[str, Any]) -> dict[str, Any]:
    metadata = dict(paper.get("metadata") or {})
    for key in [
        "authors",
        "publication_type",
        "first_publication_date",
        "is_open_access",
        "has_full_text",
        "has_pdf",
        "citation_count",
        "abstract_source",
        "context_source",
    ]:
        if key not in metadata and paper.get(key) not in (None, "", []):
            metadata[key] = paper.get(key)
    attribution = {
        "source_name": paper.get("source_name") or paper.get("source") or "literature_metadata",
        "source_url": paper.get("source_url") or paper.get("url") or "",
        "license": paper.get("license") or "metadata_only",
        "retrieved_at": paper.get("retrieved_at") or utc_now(),
        "provenance": paper.get("provenance") or "literature metadata API",
        "doi": paper.get("doi") or "",
        "pmid": paper.get("pmid") or "",
        "pmcid": paper.get("pmcid") or "",
    }
    if metadata:
        attribution["metadata"] = metadata
    return attribution


def _merge_paper(existing: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = dict(existing)
    for field in [
        "title",
        "doi",
        "pmid",
        "pmcid",
        "year",
        "journal",
        "url",
        "source_url",
        "license",
        "retrieved_at",
        "provenance",
        "citation_count",
        "publication_type",
        "first_publication_date",
        "abstract_source",
        "context_source",
        "enrichment_status",
        "enriched_at",
    ]:
        if not merged.get(field) and incoming.get(field):
            merged[field] = incoming.get(field)
    if len(str(incoming.get("abstract") or "")) > len(str(merged.get("abstract") or "")):
        merged["abstract"] = incoming.get("abstract")
        if incoming.get("abstract_source"):
            merged["abstract_source"] = incoming.get("abstract_source")
    for field in ["authors", "context_snippets"]:
        merged[field] = _unique_strings(list(merged.get(field) or []) + list(incoming.get(field) or []))
    for field in ["is_open_access", "has_full_text", "has_pdf"]:
        merged[field] = bool(merged.get(field) or incoming.get(field))
    attributions = list(merged.get("source_attributions", []) or [])
    attributions.append(_source_attribution(incoming))
    seen: set[tuple[str, str, str, str]] = set()
    deduped: list[dict[str, Any]] = []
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
    merged["source_attributions"] = deduped
    merged["source_count"] = len(deduped)
    return merged


def _normalize_paper(row: dict[str, Any], source_name: str, provenance: str) -> dict[str, Any]:
    out = dict(row)
    out["source"] = source_name
    out["source_name"] = source_name
    out["source_type"] = "paper"
    out["source_url"] = out.get("source_url") or out.get("url") or ""
    out["license"] = out.get("license") or "unknown"
    out["retrieved_at"] = out.get("retrieved_at") or utc_now()
    out["provenance"] = out.get("provenance") or provenance
    out["source_attributions"] = out.get("source_attributions") or [_source_attribution(out)]
    out["source_count"] = len(out["source_attributions"])
    out["authors"] = _unique_strings(list(out.get("authors") or []), limit=20)
    out["context_snippets"] = _unique_strings(list(out.get("context_snippets") or []), limit=12)
    out["abstract_source"] = out.get("abstract_source") or (provenance if out.get("abstract") else "")
    out["enrichment_status"] = out.get("enrichment_status") or ("abstract_available" if out.get("abstract") else "metadata_only")
    out["evidence_id"] = out.get("evidence_id") or stable_evidence_id(
        "PAPER", source_name, out.get("doi"), out.get("pmid"), out.get("title")
    )
    return out


def _safe_query(query: str) -> str:
    decision = evaluate_text_for_external_tool(query)
    if not decision.allowed:
        raise ValueError(f"{decision.code}: {decision.message}")
    return str(query or "").strip()


def _pubmed_records_from_xml(xml_text: str, retrieved_at: str = "") -> list[dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    papers: list[dict[str, Any]] = []
    for article in root.findall(".//PubmedArticle"):
        pmid = _first_text(article.find(".//MedlineCitation/PMID"))
        title = _first_text(article.find(".//ArticleTitle"))
        journal = _first_text(article.find(".//Journal/Title")) or _first_text(article.find(".//Journal/ISOAbbreviation"))
        pubdate = article.find(".//JournalIssue/PubDate")
        year = _first_text(pubdate.find("Year") if pubdate is not None else None)
        if not year and pubdate is not None:
            year_match = re.search(r"\b(19|20)\d{2}\b", _first_text(pubdate.find("MedlineDate")))
            year = year_match.group(0) if year_match else ""
        abstract_parts: list[str] = []
        for abstract_node in article.findall(".//Abstract/AbstractText"):
            label = str(abstract_node.attrib.get("Label") or "").strip()
            text = _first_text(abstract_node)
            if text:
                abstract_parts.append(f"{label}: {text}" if label else text)
        doi = _article_id(article, "doi")
        pmcid = _article_id(article, "pmc")
        papers.append(
            _normalize_paper(
                {
                    "source": "PubMed",
                    "title": title,
                    "authors": _pubmed_authors(article),
                    "pmid": pmid,
                    "pmcid": pmcid,
                    "doi": doi,
                    "year": year,
                    "journal": journal,
                    "publication_type": _pubmed_publication_types(article),
                    "abstract": " ".join(abstract_parts),
                    "abstract_source": "NCBI E-utilities efetch XML" if abstract_parts else "",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "",
                    "retrieved_at": retrieved_at or utc_now(),
                    "license": "metadata_only",
                    "provenance": "NCBI E-utilities efetch XML",
                },
                "PubMed",
                "NCBI E-utilities efetch XML",
            )
        )
    return papers


def fetch_pubmed_efetch(ids: str) -> list[dict[str, Any]]:
    ids = str(ids or "").strip()
    if not ids:
        return []
    url = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
        f"?db=pubmed&retmode=xml&id={quote_plus(ids)}&tool={quote_plus(TOOL)}&email={quote_plus(EMAIL)}"
    )
    payload = _get_text(url, cache_prefix="pubmed_efetch", cache_payload={"ids": ids})
    return _pubmed_records_from_xml(payload.get("text", ""), retrieved_at=payload.get("retrieved_at", ""))


def search_pubmed(query: str, max_results: int = 20) -> list[dict[str, Any]]:
    query = _safe_query(query)
    max_results = max(1, min(int(max_results or 20), 100))
    url = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
        f"?db=pubmed&retmode=json&sort=relevance&retmax={max_results}&tool={quote_plus(TOOL)}&email={quote_plus(EMAIL)}&term={quote_plus(query)}"
    )
    payload = _get_json(url, cache_prefix="pubmed_search", cache_payload={"query": query, "max": max_results, "sort":"relevance"})
    ids = ((payload.get("esearchresult") or {}).get("idlist") or [])[:max_results]
    if not ids:
        return []
    papers = fetch_pubmed_efetch(",".join(ids))
    return papers or fetch_paper_metadata(pmid=",".join(ids)).get("papers", [])


def search_europe_pmc(query: str, max_results: int = 20) -> list[dict[str, Any]]:
    query = _safe_query(query)
    max_results = max(1, min(int(max_results or 20), 100))
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={quote_plus(query)}&format=json&resultType=core&pageSize={max_results}"
    payload = _get_json(url, cache_prefix="europe_pmc", cache_payload={"query": query, "max": max_results,"result_type":"core"})
    out = []
    for row in ((payload.get("resultList") or {}).get("result") or [])[:max_results]:
        out.append(
            _normalize_paper({
                "source": "Europe PMC",
                "title": row.get("title", ""),
                "authors": [item.strip() for item in str(row.get("authorString") or "").split(",") if item.strip()],
                "pmid": row.get("pmid", ""),
                "pmcid": row.get("pmcid", ""),
                "doi": row.get("doi", ""),
                "year": row.get("pubYear", ""),
                "journal": row.get("journalTitle", ""),
                "publication_type": "; ".join((row.get("pubTypeList") or {}).get("pubType", [])) or row.get("pubType", ""),
                "first_publication_date": row.get("firstPublicationDate", ""),
                "abstract": row.get("abstractText", ""),
                "abstract_source": "Europe PMC search abstractText" if row.get("abstractText") else "",
                "url": f"https://europepmc.org/article/{row.get('source', 'MED')}/{row.get('id', '')}" if row.get("id") else "",
                "citation_count": row.get("citedByCount"),
                "is_open_access": str(row.get("isOpenAccess") or "").upper() == "Y",
                "has_full_text": str(row.get("inPMC") or row.get("inEPMC") or "").upper() == "Y",
                "has_pdf": str(row.get("hasPDF") or "").upper() == "Y",
                "retrieved_at": payload.get("retrieved_at", ""),
                "license": row.get("license", ""),
                "provenance": "Europe PMC REST API",
            }, "Europe PMC", "Europe PMC REST API")
        )
    return out


BLOCKED_FULL_TEXT_SECTION_RE = re.compile(
    r"\b(methods?|materials?|experimental|synthesis|preparation|protocol|procedure|supplement|data availability|acknowledg|references?)\b",
    flags=re.I,
)
RELEVANT_CONTEXT_RE = re.compile(
    r"\b(antimicrobial peptide|AMPs?|host defense peptide|hydrogel|formulation|delivery|carrier|matrix|coating|dressing|biofilm|release|stability|toxicity|cytotoxicity|hemolysis|solubility|aggregation|serum|protease|wound)\b",
    flags=re.I,
)
MEASUREMENT_CONTEXT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:%?\s*\(?\s*)?(?:wt\s*%|w/v|v/v|mol\s*%|mg/ml|ug/ml|µg/ml|μg/ml|ng/ml|mg/l|mm|um|µm|μm|%|hours?|hrs?|minutes?|mins?|°c)(?=\s|[,.;:)\]]|$)",
    flags=re.I,
)
RATIO_CONTEXT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[:/]\s*\d+(?:\.\d+)?\b")


def _sanitize_context_text(text: str, *, max_chars: int = 700) -> str:
    compact = re.sub(r"\s+", " ", str(text or "")).strip()
    if not compact:
        return ""
    compact = MEASUREMENT_CONTEXT_RE.sub("[redacted measurement]", compact)
    compact = RATIO_CONTEXT_RE.sub("[redacted ratio]", compact)
    compact = re.sub(r"\b(?:incubat(?:e|ed|ion)|steriliz(?:e|ed|ation)|autoclave(?:d)?)\b", "[redacted procedure]", compact, flags=re.I)
    compact = compact[:max_chars].strip()
    if contains_sop_like_text(compact):
        return ""
    return compact


def _section_title(section: ET.Element) -> str:
    for child in list(section):
        if _local_name(child.tag) == "title":
            return _first_text(child)
    return ""


def _abstract_from_full_text(root: ET.Element) -> str:
    parts: list[str] = []
    for abstract in _iter_local(root, "abstract"):
        for node in _iter_local(abstract, "p"):
            text = _sanitize_context_text(_first_text(node), max_chars=1200)
            if text:
                parts.append(text)
        if parts:
            break
    return " ".join(_unique_strings(parts, limit=4))[:3000]


def _context_snippets_from_full_text(root: ET.Element, limit: int = 8) -> list[str]:
    scored: list[tuple[int, str]] = []
    for section in _iter_local(root, "sec"):
        title = _section_title(section)
        if BLOCKED_FULL_TEXT_SECTION_RE.search(title):
            continue
        for paragraph in _iter_local(section, "p"):
            raw = _first_text(paragraph)
            if not RELEVANT_CONTEXT_RE.search(raw):
                continue
            if contains_sop_like_text(raw):
                continue
            text = _sanitize_context_text(raw)
            if not text:
                continue
            lower = text.lower()
            score = 0
            score += 4 if "antimicrobial peptide" in lower or re.search(r"\bamp[s]?\b", lower) else 0
            score += 3 if "hydrogel" in lower or "formulation" in lower or "delivery" in lower else 0
            score += 2 if any(term in lower for term in ["stability", "release", "toxicity", "biofilm", "solubility", "aggregation"]) else 0
            score += 1 if title else 0
            heading = _sanitize_context_text(title, max_chars=120)
            snippet = f"{heading}: {text}" if heading else text
            scored.append((score, snippet))
    return _unique_strings([snippet for _, snippet in sorted(scored, key=lambda item: item[0], reverse=True)], limit=limit)


def fetch_europe_pmc_full_text_context(pmcid: str, *, max_snippets: int = 8) -> dict[str, Any]:
    """Fetch OA Europe PMC fullTextXML and return non-operational context snippets.

    This intentionally does not store protocols, methods, recipes, or full article
    text. It only keeps short source-backed review context suitable for RAG.
    """
    clean = str(pmcid or "").strip()
    if not clean:
        return {}
    if not clean.upper().startswith("PMC"):
        clean = f"PMC{clean}"
    url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/{quote_plus(clean)}/fullTextXML"
    payload = _get_text(url, cache_prefix="europe_pmc_fulltext", cache_payload={"pmcid": clean})
    xml_text = str(payload.get("text") or "")
    if not xml_text.strip():
        return {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}
    abstract = _abstract_from_full_text(root)
    snippets = _context_snippets_from_full_text(root, limit=max_snippets)
    return {
        "pmcid": clean,
        "source_url": f"https://europepmc.org/article/PMC/{clean.replace('PMC', '')}",
        "retrieved_at": payload.get("retrieved_at") or utc_now(),
        "license": "open_access_terms_apply",
        "provenance": "Europe PMC fullTextXML section-filtered context",
        "abstract": abstract,
        "abstract_source": "Europe PMC fullTextXML abstract" if abstract else "",
        "context_snippets": snippets,
        "context_source": "Europe PMC fullTextXML non-operational sections" if snippets else "",
        "is_open_access": True,
        "has_full_text": True,
        "enrichment_status": "full_text_context" if snippets or abstract else "full_text_available_no_safe_context",
        "enriched_at": utc_now(),
    }


def resolve_doi_crossref(title_or_doi: str, rows: int = 20) -> dict[str, Any]:
    query = _safe_query(title_or_doi)
    rows = max(1, min(int(rows or 20), 100))
    if query.lower().startswith("10."):
        url = f"https://api.crossref.org/works/{quote_plus(query)}"
        payload = _get_json(url, cache_prefix="crossref_work", cache_payload={"doi": query})
        items = [payload.get("message", {})]
    else:
        url = f"https://api.crossref.org/works?rows={rows}&query.title={quote_plus(query)}"
        payload = _get_json(url, cache_prefix="crossref_title", cache_payload={"title": query, "rows": rows})
        items = ((payload.get("message") or {}).get("items") or [])[:rows]
    works = []
    for item in items:
        title = item.get("title") or [""]
        works.append(
            _normalize_paper({
                "source": "Crossref",
                "title": title[0] if isinstance(title, list) else str(title),
                "doi": item.get("DOI", ""),
                "year": (((item.get("issued") or {}).get("date-parts") or [[None]])[0] or [None])[0],
                "journal": (item.get("container-title") or [""])[0] if isinstance(item.get("container-title"), list) else "",
                "url": item.get("URL", ""),
                "license": (item.get("license") or [{}])[0].get("URL", "") if isinstance(item.get("license"), list) and item.get("license") else "",
                "retrieved_at": payload.get("retrieved_at", ""),
                "provenance": "Crossref REST API",
            }, "Crossref", "Crossref REST API")
        )
    return {"query": query, "works": works}


def search_semantic_scholar(query: str, max_results: int = 20) -> list[dict[str, Any]]:
    query = _safe_query(query)
    max_results = max(1, min(int(max_results or 20), 100))
    fields = "title,year,venue,abstract,externalIds,url,citationCount"
    url = f"https://api.semanticscholar.org/graph/v1/paper/search?query={quote_plus(query)}&limit={max_results}&fields={fields}"
    payload = _get_json(url, cache_prefix="semantic_scholar", cache_payload={"query": query, "max": max_results})
    out = []
    for row in payload.get("data", [])[:max_results]:
        external = row.get("externalIds") or {}
        out.append(
            _normalize_paper({
                "source": "Semantic Scholar",
                "title": row.get("title", ""),
                "pmid": external.get("PubMed", ""),
                "pmcid": external.get("PubMedCentral", ""),
                "doi": external.get("DOI", ""),
                "year": row.get("year", ""),
                "journal": row.get("venue", ""),
                "abstract": row.get("abstract", ""),
                "url": row.get("url", ""),
                "citation_count": row.get("citationCount"),
                "retrieved_at": payload.get("retrieved_at", ""),
                "license": "",
                "provenance": "Semantic Scholar Academic Graph API",
            }, "Semantic Scholar", "Semantic Scholar Academic Graph API")
        )
    return out


def _openalex_abstract(index: dict[str, list[int]] | None) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, offsets in index.items():
        if not isinstance(offsets, list):
            continue
        for offset in offsets:
            if isinstance(offset, int):
                positions.append((offset, str(word)))
    return " ".join(word for _, word in sorted(positions))


def search_openalex(query: str, max_results: int = 20) -> list[dict[str, Any]]:
    query = _safe_query(query)
    max_results = max(1, min(int(max_results or 20), 100))
    mailto = EMAIL if "@" in EMAIL and not EMAIL.endswith(".local") else ""
    polite = f"&mailto={quote_plus(mailto)}" if mailto else ""
    url = f"https://api.openalex.org/works?search={quote_plus(query)}&per-page={max_results}{polite}"
    payload = _get_json(url, cache_prefix="openalex", cache_payload={"query": query, "max": max_results})
    out = []
    for row in payload.get("results", [])[:max_results]:
        ids = row.get("ids") or {}
        doi = str(ids.get("doi") or "").replace("https://doi.org/", "")
        pmid = str(ids.get("pmid") or "").rstrip("/").split("/")[-1] if ids.get("pmid") else ""
        pmcid = str(ids.get("pmcid") or "").rstrip("/").split("/")[-1] if ids.get("pmcid") else ""
        primary = row.get("primary_location") or {}
        source = primary.get("source") or {}
        out.append(
            _normalize_paper(
                {
                    "source": "OpenAlex",
                    "title": row.get("display_name", ""),
                    "pmid": pmid,
                    "pmcid": pmcid,
                    "doi": doi,
                    "year": str(row.get("publication_year") or ""),
                    "journal": source.get("display_name", ""),
                    "abstract": _openalex_abstract(row.get("abstract_inverted_index")),
                    "url": row.get("doi") or row.get("id") or "",
                    "citation_count": row.get("cited_by_count"),
                    "retrieved_at": payload.get("retrieved_at", ""),
                    "license": str((primary.get("license") or "") if isinstance(primary, dict) else ""),
                    "provenance": "OpenAlex Works API",
                },
                "OpenAlex",
                "OpenAlex Works API",
            )
        )
    return out


def search_biorxiv_medrxiv(query: str, max_results: int = 20, server: str = "biorxiv", days: int = 365) -> list[dict[str, Any]]:
    query = _safe_query(query)
    server = "medrxiv" if str(server).lower() == "medrxiv" else "biorxiv"
    max_results = max(1, min(int(max_results or 20), 100))
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=max(30, min(int(days or 365), 1825)))
    url = f"https://api.biorxiv.org/details/{server}/{start.isoformat()}/{end.isoformat()}/0/json"
    payload = _get_json(url, cache_prefix=server, cache_payload={"server": server, "start": start.isoformat(), "end": end.isoformat()})
    tokens = [token for token in re.findall(r"[a-z0-9]+", query.lower()) if len(token) > 2]
    out = []
    source_name = "medRxiv" if server == "medrxiv" else "bioRxiv"
    for row in payload.get("collection", []) or []:
        blob = f"{row.get('title', '')} {row.get('abstract', '')} {row.get('category', '')}".lower()
        if tokens and sum(1 for token in tokens if token in blob) < min(3, len(tokens)):
            continue
        doi = str(row.get("doi") or "").strip()
        out.append(
            _normalize_paper(
                {
                    "source": source_name,
                    "title": row.get("title", ""),
                    "doi": doi,
                    "year": str(row.get("date", ""))[:4],
                    "journal": source_name,
                    "abstract": row.get("abstract", ""),
                    "url": f"https://doi.org/{doi}" if doi else "",
                    "retrieved_at": payload.get("retrieved_at", ""),
                    "license": row.get("license", "preprint_terms_apply"),
                    "provenance": f"{source_name} official details API filtered locally by query terms",
                },
                source_name,
                f"{source_name} official details API",
            )
        )
        if len(out) >= max_results:
            break
    return out


def fetch_paper_metadata(pmid: str | None = None, pmcid: str | None = None, doi: str | None = None) -> dict[str, Any]:
    if doi and not pmid and not pmcid:
        return {"papers": resolve_doi_crossref(doi).get("works", [])}
    ids = str(pmid or pmcid or "").strip()
    if not ids:
        return {"papers": []}
    efetch = fetch_pubmed_efetch(ids)
    if efetch:
        return {"papers": efetch}
    url = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
        f"?db=pubmed&retmode=json&id={quote_plus(ids)}&tool={quote_plus(TOOL)}&email={quote_plus(EMAIL)}"
    )
    payload = _get_json(url, cache_prefix="pubmed_summary", cache_payload={"ids": ids})
    result = payload.get("result") or {}
    papers = []
    for pid in result.get("uids", []):
        row = result.get(pid) or {}
        article_ids = row.get("articleids") or []
        doi_value = next((item.get("value") for item in article_ids if item.get("idtype") == "doi"), "")
        pmc_value = next((item.get("value") for item in article_ids if item.get("idtype") == "pmc"), "")
        papers.append(
            _normalize_paper({
                "source": "PubMed",
                "title": row.get("title", ""),
                "pmid": pid,
                "pmcid": pmc_value,
                "doi": doi_value,
                "year": str(row.get("pubdate", ""))[:4],
                "journal": row.get("fulljournalname", row.get("source", "")),
                "abstract": "",
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
                "retrieved_at": payload.get("retrieved_at", ""),
                "license": "",
                "provenance": "NCBI E-utilities esummary",
            }, "PubMed", "NCBI E-utilities esummary")
        )
    return {"papers": papers}


ASSAY_RE = re.compile(r"\b(MIC|MBC|HC50|IC50|hemolysis|cytotoxicity|stability|antibiofilm)\b", re.IGNORECASE)
VALUE_RE = re.compile(r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>uM|µM|μM|ug/ml|µg/ml|μg/ml|ng/ml|mg/L|%)", re.IGNORECASE)


def extract_amp_claims(text_or_abstract: str, source: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    source = source or {}
    text = re.sub(r"\s+", " ", str(text_or_abstract or "")).strip()
    if not text:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", text)
    claims = []
    for sentence in sentences:
        if not ASSAY_RE.search(sentence) and "antimicrobial peptide" not in sentence.lower() and "amp" not in sentence.lower():
            continue
        assay = ASSAY_RE.search(sentence)
        value = VALUE_RE.search(sentence)
        target = extract_target_hint(sentence)
        claim = normalize_evidence_record(
            {
                "evidence_id": stable_evidence_id("CLAIM", source.get("pmid"), source.get("doi"), sentence[:240]),
                "source_type": "paper" if source.get("pmid") or source.get("doi") else "metadata",
                "source_name": source.get("source_name") or source.get("source") or "literature_metadata",
                "source_url": source.get("source_url") or source.get("url") or "",
                "license": source.get("license") or "unknown",
                "retrieved_at": source.get("retrieved_at") or utc_now(),
                "provenance": source.get("provenance") or "AMP claim extractor v1 metadata/abstract",
                "peptide_name": "",
                "sequence": "",
                "target_species": target,
                "target_strain": "",
                "assay_type": assay.group(1).upper() if assay else "unknown",
                "value": value.group("value") if value else "",
                "unit": value.group("unit") if value else "",
                "condition": {"medium": "", "salt": "", "serum": "", "pH": "", "temperature": "", "time": ""},
                "target": target,
                "claim": sentence[:500],
                "evidence_sentence": sentence[:500],
                "source": {
                    "title": source.get("title", ""),
                    "pmid": source.get("pmid", ""),
                    "pmcid": source.get("pmcid", ""),
                    "doi": source.get("doi", ""),
                    "year": source.get("year", ""),
                },
                "evidence_grade": "E3" if source.get("pmid") or source.get("doi") else "E5",
                "confidence": 0.55 if value else 0.35,
            },
            default_provenance="AMP claim extractor v1",
        )
        claims.append(claim)
    return claims[:20]


def cache_literature_result(query_hash: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(query_hash or "query"))
    path = CACHE_DIR / f"{safe}.json"
    if payload is not None:
        payload = dict(payload)
        payload["cached_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if not path.exists():
        return {"cache_hit": False, "path": str(path)}
    return {"cache_hit": True, "path": str(path), "payload": json.loads(path.read_text(encoding="utf-8"))}


def search_literature_all(query: str, max_results: int = 10, sources: list[str] | None = None) -> dict[str, Any]:
    """Search official metadata APIs, deduplicate papers, and extract claims."""
    query = _safe_query(query)
    max_results = max(1, min(int(max_results or 10), 100))
    wanted = {str(src).strip().lower() for src in (sources or ["pubmed", "europe_pmc", "crossref", "semantic_scholar", "openalex"])}
    errors: list[dict[str, str]] = []
    papers: list[dict[str, Any]] = []
    calls = [
        ("pubmed", lambda: search_pubmed(query, max_results=max_results)),
        ("europe_pmc", lambda: search_europe_pmc(query, max_results=max_results)),
        ("crossref", lambda: resolve_doi_crossref(query, rows=max_results).get("works", [])),
        ("semantic_scholar", lambda: search_semantic_scholar(query, max_results=max_results)),
        ("openalex", lambda: search_openalex(query, max_results=max_results)),
        ("biorxiv", lambda: search_biorxiv_medrxiv(query, max_results=max_results, server="biorxiv")),
        ("medrxiv", lambda: search_biorxiv_medrxiv(query, max_results=max_results, server="medrxiv")),
    ]
    for name, fn in calls:
        if name not in wanted:
            continue
        try:
            papers.extend(fn())
        except Exception as exc:
            errors.append({"source": name, "error": str(exc)})

    deduped: dict[str, dict[str, Any]] = {}
    for paper in papers:
        key = _paper_key(paper)
        existing = deduped.get(key)
        if existing:
            deduped[key] = _merge_paper(existing, paper)
        else:
            deduped[key] = paper
    ranked = sorted(
        deduped.values(),
        key=lambda row: (
            bool(row.get("abstract")),
            int(row.get("year") or 0) if str(row.get("year") or "").isdigit() else 0,
            int(row.get("citation_count") or 0),
        ),
        reverse=True,
    )[:max_results]

    claims: list[dict[str, Any]] = []
    for paper in ranked:
        text = str(paper.get("abstract") or paper.get("title") or "")
        claims.extend(extract_amp_claims(text, paper))
    public_claims = [public_evidence_record(row) for row in claims]
    audit = audit_evidence_records(public_claims)
    cache_literature_result(
        stable_evidence_id("LITQUERY", query),
        {"query": query, "papers": ranked, "claims": public_claims, "audit": audit, "errors": errors},
    )
    return {
        "schema": "amp_literature_search_v1",
        "query": query,
        "sources": sorted(wanted),
        "retrieval_policy": "official_api_metadata_and_abstract_only",
        "papers": ranked,
        "claims": public_claims,
        "audit": audit,
        "errors": errors,
    }
