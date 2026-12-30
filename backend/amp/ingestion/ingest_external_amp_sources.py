from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from runtime.project_paths import runtime_root


USER_AGENT = "Aegis-AMP-DataHub/1.0"
TIMEOUT = 30


def external_amp_root() -> Path:
    root = runtime_root() / "amp_data" / "external_sources"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _canonical_sequence(value: Any) -> str:
    return re.sub(r"[^A-Z]", "", str(value or "").upper())


def _stable_id(prefix: str, *parts: Any) -> str:
    text = "|".join(str(part or "") for part in parts)
    return f"{prefix}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def _get_text(url: str, *, cache_name: str, refresh: bool = False) -> str:
    cache_path = external_amp_root() / cache_name
    if cache_path.exists() and not refresh:
        return cache_path.read_text(encoding="utf-8", errors="ignore")
    response = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    text = response.text
    cache_path.write_text(text, encoding="utf-8")
    return text


def fetch_peplab_antimicrobial_rows(*, refresh: bool = False) -> list[dict[str, Any]]:
    """Fetch PEP Lab antimicrobial CSV from the public download endpoint."""
    url = "https://www.pep-lab.info/PepLab_Antimicrobial.csv"
    text = _get_text(url, cache_name="peplab_antimicrobial.csv", refresh=refresh)
    rows: list[dict[str, Any]] = []
    for row in csv.DictReader(io.StringIO(text), delimiter=";"):
        sequence = _canonical_sequence(row.get("sequence"))
        if not sequence:
            continue
        source_id = str(row.get("PepLab ID") or row.get("id") or _stable_id("peplab", sequence))
        rows.append(
            {
                "source_database": "PEP Lab",
                "source_type": "database",
                "source_id": source_id,
                "evidence_id": f"peplab:{source_id}",
                "name": source_id,
                "sequence": sequence,
                "sequence_length": len(sequence),
                "activity": str(row.get("activity") or "Antimicrobial"),
                "activity_labels": ["antimicrobial"],
                "claim": f"PEP Lab antimicrobial peptide metadata record for {source_id}.",
                "source_url": url,
                "url": url,
                "license": "PEP_Lab_terms_apply",
                "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "provenance": "PEP Lab public antimicrobial CSV download",
                "evidence_grade": "E3",
            }
        )
    return rows


def _uniprot_next_link(headers: dict[str, str]) -> str:
    link = headers.get("Link", "")
    match = re.search(r"<([^>]+)>;\s*rel=\"next\"", link)
    return match.group(1) if match else ""


def fetch_uniprot_antimicrobial_rows(
    *,
    max_records: int | None = None,
    reviewed_only: bool = False,
    refresh: bool = False,
) -> list[dict[str, Any]]:
    """Fetch short UniProt entries annotated with antimicrobial keyword.

    This is an official metadata/API import. Rows remain database-annotation
    evidence, not a measured activity claim.
    """
    suffix = "_reviewed" if reviewed_only else ""
    limit_suffix = f"_limit{int(max_records)}" if max_records is not None else ""
    cache_path = external_amp_root() / f"uniprot_antimicrobial{suffix}{limit_suffix}.tsv"
    if cache_path.exists() and not refresh:
        text = cache_path.read_text(encoding="utf-8", errors="ignore")
    else:
        query = "(keyword:Antimicrobial) AND (length:[2 TO 200])"
        if reviewed_only:
            query += " AND (reviewed:true)"
        fields = "accession,id,protein_name,organism_name,length,sequence,keyword,cc_function,lit_pubmed_id"
        url = (
            "https://rest.uniprot.org/uniprotkb/search"
            f"?query={quote(query)}&format=tsv&fields={fields}&size=500"
        )
        chunks: list[str] = []
        next_url = url
        while next_url:
            response = requests.get(next_url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            chunk = response.text
            if chunks:
                chunk = "\n".join(chunk.splitlines()[1:])
            chunks.append(chunk.strip())
            if max_records is not None:
                current_rows = max(0, sum(len(chunk.splitlines()) - 1 for chunk in chunks))
                if current_rows >= max_records:
                    break
            next_url = _uniprot_next_link(response.headers)
        text = "\n".join(part for part in chunks if part)
        cache_path.write_text(text, encoding="utf-8")

    rows: list[dict[str, Any]] = []
    for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
        sequence = _canonical_sequence(row.get("Sequence"))
        if not sequence:
            continue
        accession = str(row.get("Entry") or "").strip()
        entry_name = str(row.get("Entry Name") or accession).strip()
        keywords = str(row.get("Keywords") or "")
        function = str(row.get("Function [CC]") or "")
        pubmed = str(row.get("PubMed ID") or "").strip()
        source_id = accession or _stable_id("uniprot", sequence)
        rows.append(
            {
                "source_database": "UniProt antimicrobial",
                "source_type": "database",
                "source_id": source_id,
                "evidence_id": f"uniprot:{source_id}",
                "name": entry_name,
                "aliases": [row.get("Protein names", "")],
                "sequence": sequence,
                "sequence_length": len(sequence),
                "source_organism": row.get("Organism", ""),
                "activity": keywords or "UniProt antimicrobial keyword annotation",
                "activity_labels": ["antimicrobial"],
                "claim": function[:1000] or f"UniProt antimicrobial keyword metadata record for {entry_name}.",
                "citation": pubmed,
                "source_url": f"https://www.uniprot.org/uniprotkb/{accession}/entry" if accession else "https://www.uniprot.org/",
                "url": f"https://www.uniprot.org/uniprotkb/{accession}/entry" if accession else "https://www.uniprot.org/",
                "license": "UniProt_terms_apply",
                "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "provenance": "UniProt REST API antimicrobial keyword import",
                "evidence_grade": "E3" if pubmed else "E4",
            }
        )
        if max_records is not None and len(rows) >= max_records:
            break
    return rows


def fetch_external_amp_rows(
    *,
    sources: list[str] | None = None,
    max_records_per_source: int | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    wanted = {str(source).strip().lower() for source in (sources or ["peplab", "uniprot"]) if str(source).strip()}
    payload: dict[str, Any] = {"schema": "ampilot_external_amp_sources_v1", "sources": {}, "errors": []}
    if "peplab" in wanted:
        try:
            rows = fetch_peplab_antimicrobial_rows(refresh=refresh)
            payload["sources"]["peplab"] = rows[: max_records_per_source or len(rows)]
        except Exception as exc:
            payload["errors"].append({"source": "peplab", "error": str(exc)[:500]})
    if "uniprot" in wanted:
        try:
            payload["sources"]["uniprot"] = fetch_uniprot_antimicrobial_rows(max_records=max_records_per_source, refresh=refresh)
        except Exception as exc:
            payload["errors"].append({"source": "uniprot", "error": str(exc)[:500]})
    return payload
