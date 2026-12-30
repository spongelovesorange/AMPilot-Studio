from __future__ import annotations

import hashlib
import html
import json
import math
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable

import requests

from amp.data_quality.schemas import utc_now
from amp.data_quality.validators import contains_sequence_edit_strategy, contains_sop_like_text
from runtime.project_paths import runtime_root


SCHEMA = "ampilot_part_libraries_v1"
USER_AGENT = "Aegis-AMP-PartCrawler/1.0"
TIMEOUT = 30
IGEM_API_BASE = "https://api.registry.igem.org/v1"

ADDGENE_QUERIES = [
    "promoter",
    "ribosome binding site",
    "terminator",
    "reporter",
    "expression vector",
    "plasmid backbone",
    "protein tag",
    "linker",
    "secretion",
    "antimicrobial peptide",
    "defensin",
    "nisin",
]

INFO_SOURCE_PAGES = [
    {
        "source_name": "iGEM Registry",
        "source_url": "https://registry.igem.org/",
        "license": "iGEM Registry public metadata; CC-BY-4.0 documentation notice; API terms apply",
        "provenance": "Official iGEM Registry web application",
    },
    {
        "source_name": "Legacy iGEM Registry",
        "source_url": "https://parts.igem.org/",
        "license": "iGEM Registry terms apply",
        "provenance": "Legacy read-only Registry landing page",
    },
    {
        "source_name": "SynBioHub",
        "source_url": "https://synbiohub.org/",
        "license": "SynBioHub terms apply",
        "provenance": "Official SynBioHub public landing page",
    },
    {
        "source_name": "JBEI ICE Public Registry",
        "source_url": "https://public-registry.jbei.org/",
        "license": "JBEI ICE terms apply",
        "provenance": "JBEI ICE public registry landing page",
    },
    {
        "source_name": "SEVA plasmids",
        "source_url": "https://seva-plasmids.com/",
        "license": "SEVA website terms apply",
        "provenance": "SEVA official website",
    },
    {
        "source_name": "SEVA plasmids",
        "source_url": "https://seva-plasmids.com/find-your-plasmid/",
        "license": "SEVA website terms apply",
        "provenance": "SEVA find-your-plasmid page",
    },
    {
        "source_name": "SEVA plasmids",
        "source_url": "https://seva-plasmids.com/pseva-sib-collection/",
        "license": "SEVA website terms apply",
        "provenance": "SEVA pSEVA-sib collection page",
    },
    {
        "source_name": "SEVA plasmids",
        "source_url": "https://seva-plasmids.com/backbone-modules-nomenclature/",
        "license": "SEVA website terms apply",
        "provenance": "SEVA backbone module nomenclature page",
    },
    {
        "source_name": "Addgene",
        "source_url": "https://www.addgene.org/browse/",
        "license": "Addgene terms apply",
        "provenance": "Addgene public browse page",
    },
    {
        "source_name": "Open Biofoundry",
        "source_url": "https://openbiofoundry.org/",
        "license": "Open Biofoundry terms apply",
        "provenance": "Open Biofoundry public landing page",
    },
]


def part_libraries_root() -> Path:
    root = runtime_root() / "part_libraries"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _stable_id(prefix: str, *parts: Any) -> str:
    text = "|".join(str(part or "") for part in parts)
    return f"{prefix}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}"


def _sha256(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _headers(accept: str = "application/json") -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
    }


def _clean_text(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = text.replace("\r", "\n")
    text = re.sub(r"(?is)<(script|style|noscript|svg|canvas).*?</\1>", " ", text)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</(p|div|section|article|li|h[1-6]|tr)>", "\n", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _redact_sequence_like_text(value: Any) -> str:
    text = _clean_text(value)
    # Long nucleotide strings can appear inside part descriptions. Keep a marker
    # rather than storing reusable raw sequence text in the metadata/RAG layer.
    text = re.sub(r"(?<![A-Za-z0-9])[ACGTURYKMSWBDHVNX-]{40,}(?![A-Za-z0-9])", "[REDACTED_SEQUENCE_LIKE_STRING]", text, flags=re.I)
    return text


def _safety_flags(text: str) -> dict[str, bool]:
    return {
        "sop_like": contains_sop_like_text(text),
        "sequence_edit_strategy": contains_sequence_edit_strategy(text),
    }


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _flatten_chassis(chassis: Any) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(chassis, dict):
        return {"designed_for": [], "characterised_in": []}
    out: dict[str, list[dict[str, Any]]] = {"designed_for": [], "characterised_in": []}
    for raw_key, out_key in [("designedFor", "designed_for"), ("characterisedIn", "characterised_in")]:
        values = chassis.get(raw_key)
        if not isinstance(values, list):
            continue
        for item in values:
            if not isinstance(item, dict):
                continue
            out[out_key].append(
                {
                    "id": item.get("id"),
                    "scientific_name": item.get("scientificName"),
                    "common_name": item.get("commonName"),
                    "rank": item.get("rank"),
                }
            )
    return out


def normalize_igem_part(row: dict[str, Any], *, retrieved_at: str | None = None) -> dict[str, Any]:
    sequence = str(row.get("sequence") or "")
    role = row.get("role") if isinstance(row.get("role"), dict) else {}
    slug = str(row.get("slug") or "").strip()
    name = str(row.get("name") or "").strip()
    uuid = str(row.get("uuid") or "").strip()
    description = _redact_sequence_like_text(row.get("description") or "")
    title = _redact_sequence_like_text(row.get("title") or "")
    external_source = _redact_sequence_like_text(row.get("source") or "")
    record_id = _stable_id("igem_part", uuid or name or slug)
    source_url = f"https://registry.igem.org/parts/{slug or name}" if (slug or name) else "https://registry.igem.org/parts/search"
    flags = _safety_flags(" ".join([title, description, str(role.get("label") or "")]))
    payload = {
        "uuid": uuid,
        "name": name,
        "slug": slug,
        "status": row.get("status"),
        "title": title,
        "description": description,
        "role": role,
        "license_uuid": row.get("licenseUUID"),
        "external_source": external_source,
        "audit": row.get("audit") if isinstance(row.get("audit"), dict) else {},
        "chassis": _flatten_chassis(row.get("chassis")),
        "source_payload_keys": sorted(k for k in row.keys() if k != "sequence"),
    }
    return {
        "record_id": record_id,
        "source_library": "iGEM Registry",
        "source_id": name or uuid or slug,
        "uuid": uuid,
        "name": name,
        "slug": slug,
        "title": title,
        "description": description,
        "part_type": str(role.get("label") or ""),
        "role_accession": str(role.get("accession") or ""),
        "status": str(row.get("status") or ""),
        "source_url": source_url,
        "external_source": external_source,
        "sequence_available": bool(sequence),
        "sequence_length": len(sequence) if sequence else 0,
        "sequence_sha256": f"sha256:{_sha256(sequence)}" if sequence else "",
        "raw_sequence_stored": False,
        "license": "iGEM Registry public metadata; CC-BY-4.0 documentation notice; API terms apply",
        "retrieved_at": retrieved_at or utc_now(),
        "provenance": "iGEM Registry v1 API /parts; raw sequence discarded after length/hash calculation",
        "tags": ["igem", "registry", str(role.get("label") or "").lower().replace(" ", "_")],
        "chassis": payload["chassis"],
        "safety_flags": flags,
        "rag_eligible": not flags["sop_like"] and not flags["sequence_edit_strategy"],
        "payload": payload,
    }


def _fetch_igem_page(page: int, page_size: int, *, retries: int = 6) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(1, max(1, retries) + 1):
        try:
            response = requests.get(
                f"{IGEM_API_BASE}/parts",
                params={"page": page, "pageSize": page_size},
                headers=_headers(),
                timeout=(10, 90),
            )
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                wait_seconds = int(retry_after) if str(retry_after or "").isdigit() else min(180, 30 * attempt)
                time.sleep(wait_seconds)
                response.raise_for_status()
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("iGEM API returned a non-object JSON payload")
            return payload
        except Exception as exc:  # pragma: no cover - external network behavior
            last_error = exc
            if attempt < retries:
                time.sleep(min(20, 2 * attempt))
    raise RuntimeError(str(last_error or "unknown iGEM API error"))


def iter_igem_parts(
    *,
    page_size: int = 100,
    max_pages: int | None = None,
    start_page: int = 1,
    end_page: int | None = None,
    request_delay: float = 0.0,
) -> Iterable[tuple[list[dict[str, Any]], dict[str, Any]]]:
    page_size = max(1, min(int(page_size or 100), 100))
    first = _fetch_igem_page(1, page_size)
    total = int(first.get("total") or len(first.get("data") or []))
    total_pages = max(1, math.ceil(total / page_size))
    start_page = max(1, int(start_page or 1))
    if max_pages is not None:
        total_pages = min(total_pages, start_page + max(1, int(max_pages)) - 1)
    if end_page is not None:
        total_pages = min(total_pages, max(start_page, int(end_page)))
    for page in range(start_page, total_pages + 1):
        try:
            payload = first if page == 1 else _fetch_igem_page(page, page_size)
        except Exception as exc:  # pragma: no cover - external network behavior
            yield [], {
                "page": page,
                "page_size": page_size,
                "total": total,
                "total_pages": total_pages,
                "error": str(exc)[:500],
            }
            continue
        retrieved_at = utc_now()
        if request_delay > 0 and page > start_page:
            time.sleep(request_delay)
        yield [normalize_igem_part(row, retrieved_at=retrieved_at) for row in payload.get("data", []) if isinstance(row, dict)], {
            "page": page,
            "page_size": page_size,
            "total": int(payload.get("total") or total),
            "total_pages": total_pages,
        }


def _field_value(block: str, label: str) -> str:
    pattern = rf'<span class="field-label">{re.escape(label)}</span>\s*</div>\s*<div class="[^"]*">(?P<value>.*?)</div>'
    match = re.search(pattern, block, flags=re.I | re.S)
    return _redact_sequence_like_text(match.group("value")) if match else ""


def parse_addgene_search_results(html_text: str, *, query: str, retrieved_at: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for block in re.split(r'<li class="list-group-item">', html_text):
        id_match = re.search(r'id="Plasmids-(?P<id>\d+)"', block)
        if not id_match:
            continue
        plasmid_id = id_match.group("id")
        link_match = re.search(rf'<a href="/{re.escape(plasmid_id)}/">(?P<name>.*?)</a>', block, flags=re.I | re.S)
        name = _redact_sequence_like_text(link_match.group("name")) if link_match else f"Addgene plasmid {plasmid_id}"
        category_match = re.search(r'<span class="field-label result-item-category">(?P<category>.*?)</span>', block, flags=re.I | re.S)
        category = _redact_sequence_like_text(category_match.group("category")) if category_match else "Plasmid"
        purpose = _field_value(block, "Purpose")
        depositor = _field_value(block, "Depositor")
        publication = _field_value(block, "Publication")
        source_url = f"https://www.addgene.org/{plasmid_id}/"
        text = " ".join([name, purpose, depositor, publication])
        flags = _safety_flags(text)
        payload = {
            "plasmid_id": plasmid_id,
            "name": name,
            "category": category,
            "purpose": purpose,
            "depositor": depositor,
            "publication": publication,
            "query": query,
        }
        rows.append(
            {
                "record_id": _stable_id("addgene_plasmid", plasmid_id),
                "source_library": "Addgene",
                "source_id": plasmid_id,
                "uuid": "",
                "name": name,
                "slug": plasmid_id,
                "title": name,
                "description": purpose,
                "part_type": category,
                "role_accession": "",
                "status": "public_catalog_metadata",
                "source_url": source_url,
                "external_source": "https://www.addgene.org/search/catalog/plasmids/",
                "sequence_available": False,
                "sequence_length": 0,
                "sequence_sha256": "",
                "raw_sequence_stored": False,
                "license": "Addgene terms apply",
                "retrieved_at": retrieved_at or utc_now(),
                "provenance": f"Addgene public catalog search result page; query={query}",
                "tags": ["addgene", "plasmid", query],
                "chassis": {"designed_for": [], "characterised_in": []},
                "safety_flags": flags,
                "rag_eligible": not flags["sop_like"] and not flags["sequence_edit_strategy"],
                "payload": payload,
            }
        )
    return rows


def fetch_addgene_records(*, queries: list[str] | None = None, pages_per_query: int = 4, page_size: int = 50) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    queries = queries or ADDGENE_QUERIES
    page_size = max(1, min(int(page_size or 50), 50))
    pages_per_query = max(1, int(pages_per_query or 1))
    records_by_id: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for query in queries:
        for page in range(1, pages_per_query + 1):
            url = "https://www.addgene.org/search/catalog/plasmids/"
            try:
                response = requests.get(
                    url,
                    params={"q": query, "page_number": page, "page_size": page_size},
                    headers=_headers("text/html,*/*"),
                    timeout=TIMEOUT,
                )
                response.raise_for_status()
                for record in parse_addgene_search_results(response.text, query=query, retrieved_at=utc_now()):
                    records_by_id[record["record_id"]] = record
                time.sleep(0.08)
            except Exception as exc:  # pragma: no cover - external network behavior
                errors.append({"source": "Addgene", "query": query, "page": page, "error": str(exc)[:500]})
                break
    return list(records_by_id.values()), errors


def parse_seva_records(html_text: str, *, source_url: str, retrieved_at: str | None = None) -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for match in re.finditer(r"\bpSEVA[A-Za-z0-9_.-]{2,}\b", html_text, flags=re.I):
        name = match.group(0).strip().rstrip(".,;:")
        if name.lower().endswith((".gb", ".gbk", ".ape", ".fasta")):
            part_name = re.sub(r"\.(gb|gbk|ape|fasta)$", "", name, flags=re.I)
        else:
            part_name = name
        source_id = part_name
        context = _redact_sequence_like_text(html_text[max(0, match.start() - 240) : match.end() + 360])
        flags = _safety_flags(context)
        records[_stable_id("seva", source_id)] = {
            "record_id": _stable_id("seva", source_id),
            "source_library": "SEVA plasmids",
            "source_id": source_id,
            "uuid": "",
            "name": source_id,
            "slug": source_id,
            "title": source_id,
            "description": context,
            "part_type": "plasmid_vector_metadata",
            "role_accession": "",
            "status": "public_catalog_metadata",
            "source_url": source_url,
            "external_source": "https://seva-plasmids.com/",
            "sequence_available": name != part_name,
            "sequence_length": 0,
            "sequence_sha256": "",
            "raw_sequence_stored": False,
            "license": "SEVA website terms apply",
            "retrieved_at": retrieved_at or utc_now(),
            "provenance": "SEVA public website pSEVA metadata extraction; raw GenBank/sequence files not downloaded",
            "tags": ["seva", "plasmid", "vector"],
            "chassis": {"designed_for": [], "characterised_in": []},
            "safety_flags": flags,
            "rag_eligible": not flags["sop_like"] and not flags["sequence_edit_strategy"],
            "payload": {"context": context, "matched_name": name},
        }
    return list(records.values())


def fetch_source_pages() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    pages: list[dict[str, Any]] = []
    seva_records: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []
    for source in INFO_SOURCE_PAGES:
        try:
            response = requests.get(source["source_url"], headers=_headers("text/html,*/*"), timeout=TIMEOUT)
            response.raise_for_status()
            text = _redact_sequence_like_text(response.text)
            title_match = re.search(r"<title[^>]*>(.*?)</title>", response.text, flags=re.I | re.S)
            title = _clean_text(title_match.group(1)) if title_match else source["source_name"]
            page_record = {
                "source_name": source["source_name"],
                "source_url": source["source_url"],
                "license": source["license"],
                "retrieved_at": utc_now(),
                "provenance": source["provenance"],
                "title": title,
                "text": text[:60000],
                "text_sha256": f"sha256:{_sha256(text)}",
            }
            pages.append(page_record)
            if source["source_name"] == "SEVA plasmids":
                for record in parse_seva_records(response.text, source_url=source["source_url"], retrieved_at=page_record["retrieved_at"]):
                    seva_records[record["record_id"]] = record
            time.sleep(0.05)
        except Exception as exc:  # pragma: no cover - external network behavior
            errors.append({"source": source["source_name"], "url": source["source_url"], "error": str(exc)[:500]})
    return pages, list(seva_records.values()), errors


def _init_sqlite(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS part_records (
            record_id TEXT PRIMARY KEY,
            source_library TEXT,
            source_id TEXT,
            uuid TEXT,
            name TEXT,
            slug TEXT,
            title TEXT,
            description TEXT,
            part_type TEXT,
            role_accession TEXT,
            status TEXT,
            source_url TEXT,
            external_source TEXT,
            sequence_available INTEGER,
            sequence_length INTEGER,
            sequence_sha256 TEXT,
            raw_sequence_stored INTEGER,
            license TEXT,
            retrieved_at TEXT,
            provenance TEXT,
            tags_json TEXT,
            chassis_json TEXT,
            safety_flags_json TEXT,
            rag_eligible INTEGER,
            payload_json TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_records_source_library ON part_records(source_library)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_records_source_id ON part_records(source_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_records_name ON part_records(name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_records_part_type ON part_records(part_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_part_records_sequence_sha256 ON part_records(sequence_sha256)")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS source_pages (
            source_url TEXT PRIMARY KEY,
            source_name TEXT,
            title TEXT,
            license TEXT,
            retrieved_at TEXT,
            provenance TEXT,
            text_sha256 TEXT,
            payload_json TEXT
        )
        """
    )
    return conn


def _record_tuple(record: dict[str, Any]) -> tuple[Any, ...]:
    return (
        record.get("record_id"),
        record.get("source_library"),
        record.get("source_id"),
        record.get("uuid"),
        record.get("name"),
        record.get("slug"),
        record.get("title"),
        record.get("description"),
        record.get("part_type"),
        record.get("role_accession"),
        record.get("status"),
        record.get("source_url"),
        record.get("external_source"),
        1 if record.get("sequence_available") else 0,
        int(record.get("sequence_length") or 0),
        record.get("sequence_sha256"),
        1 if record.get("raw_sequence_stored") else 0,
        record.get("license"),
        record.get("retrieved_at"),
        record.get("provenance"),
        _json_dumps(record.get("tags") or []),
        _json_dumps(record.get("chassis") or {}),
        _json_dumps(record.get("safety_flags") or {}),
        1 if record.get("rag_eligible") else 0,
        _json_dumps(record.get("payload") or {}),
    )


def _insert_records(conn: sqlite3.Connection, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    conn.executemany(
        """
        INSERT OR REPLACE INTO part_records (
            record_id, source_library, source_id, uuid, name, slug, title, description,
            part_type, role_accession, status, source_url, external_source,
            sequence_available, sequence_length, sequence_sha256, raw_sequence_stored,
            license, retrieved_at, provenance, tags_json, chassis_json, safety_flags_json,
            rag_eligible, payload_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [_record_tuple(record) for record in records],
    )


def _write_jsonl_rows(handle: Any, records: list[dict[str, Any]]) -> None:
    for record in records:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _record_from_sqlite_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "record_id": row["record_id"],
        "source_library": row["source_library"],
        "source_id": row["source_id"],
        "uuid": row["uuid"],
        "name": row["name"],
        "slug": row["slug"],
        "title": row["title"],
        "description": row["description"],
        "part_type": row["part_type"],
        "role_accession": row["role_accession"],
        "status": row["status"],
        "source_url": row["source_url"],
        "external_source": row["external_source"],
        "sequence_available": bool(row["sequence_available"]),
        "sequence_length": int(row["sequence_length"] or 0),
        "sequence_sha256": row["sequence_sha256"],
        "raw_sequence_stored": bool(row["raw_sequence_stored"]),
        "license": row["license"],
        "retrieved_at": row["retrieved_at"],
        "provenance": row["provenance"],
        "tags": json.loads(row["tags_json"] or "[]"),
        "chassis": json.loads(row["chassis_json"] or "{}"),
        "safety_flags": json.loads(row["safety_flags_json"] or "{}"),
        "rag_eligible": bool(row["rag_eligible"]),
        "payload": json.loads(row["payload_json"] or "{}"),
    }


def _rewrite_records_jsonl_from_sqlite(conn: sqlite3.Connection, path: Path) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in conn.execute("SELECT * FROM part_records ORDER BY source_library, source_id"):
            handle.write(json.dumps(_record_from_sqlite_row(row), ensure_ascii=False, sort_keys=True) + "\n")


def ingest_part_libraries(
    *,
    include_igem: bool = True,
    include_addgene: bool = True,
    include_source_pages: bool = True,
    igem_page_size: int = 100,
    max_igem_pages: int | None = None,
    igem_start_page: int = 1,
    igem_end_page: int | None = None,
    igem_request_delay: float = 0.0,
    addgene_pages_per_query: int = 4,
    addgene_page_size: int = 50,
    addgene_queries: list[str] | None = None,
    append_existing: bool = False,
) -> dict[str, Any]:
    root = part_libraries_root()
    sqlite_path = root / "part_libraries.sqlite"
    records_path = root / "records.jsonl"
    source_pages_path = root / "source_pages.jsonl"
    manifest_path = root / "manifest.json"
    started = time.time()
    errors: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}
    total_records = 0
    raw_sequence_stored = False

    if sqlite_path.exists() and not append_existing:
        sqlite_path.unlink()
    if not append_existing:
        for sidecar in [sqlite_path.with_suffix(".sqlite-wal"), sqlite_path.with_suffix(".sqlite-shm")]:
            if sidecar.exists():
                sidecar.unlink()
    conn = _init_sqlite(sqlite_path)
    try:
        records_mode = "a" if append_existing else "w"
        with records_path.open(records_mode, encoding="utf-8") as records_handle:
            if include_igem:
                try:
                    for records, page_info in iter_igem_parts(
                        page_size=igem_page_size,
                        max_pages=max_igem_pages,
                        start_page=igem_start_page,
                        end_page=igem_end_page,
                        request_delay=igem_request_delay,
                    ):
                        if page_info.get("error"):
                            errors.append({"source": "iGEM Registry", "page": page_info["page"], "error": page_info["error"]})
                            print(
                                json.dumps(
                                    {
                                        "source": "iGEM Registry",
                                        "page": page_info["page"],
                                        "status": "skipped",
                                        "error": page_info["error"],
                                    },
                                    ensure_ascii=True,
                                ),
                                flush=True,
                            )
                            continue
                        _insert_records(conn, records)
                        _write_jsonl_rows(records_handle, records)
                        total_records += len(records)
                        source_counts["iGEM Registry"] = source_counts.get("iGEM Registry", 0) + len(records)
                        if page_info["page"] % 25 == 0 or page_info["page"] == page_info["total_pages"]:
                            conn.commit()
                            print(
                                json.dumps(
                                    {
                                        "source": "iGEM Registry",
                                        "page": page_info["page"],
                                        "total_pages": page_info["total_pages"],
                                        "records": source_counts["iGEM Registry"],
                                    },
                                    ensure_ascii=True,
                                ),
                                flush=True,
                            )
                except Exception as exc:  # pragma: no cover - external network behavior
                    errors.append({"source": "iGEM Registry", "error": str(exc)[:500]})

            if include_addgene:
                records, addgene_errors = fetch_addgene_records(
                    queries=addgene_queries,
                    pages_per_query=addgene_pages_per_query,
                    page_size=addgene_page_size,
                )
                errors.extend(addgene_errors)
                _insert_records(conn, records)
                _write_jsonl_rows(records_handle, records)
                total_records += len(records)
                source_counts["Addgene"] = source_counts.get("Addgene", 0) + len(records)

            source_pages: list[dict[str, Any]] = []
            if include_source_pages:
                pages, seva_records, page_errors = fetch_source_pages()
                source_pages = pages
                errors.extend(page_errors)
                _insert_records(conn, seva_records)
                _write_jsonl_rows(records_handle, seva_records)
                total_records += len(seva_records)
                if seva_records:
                    source_counts["SEVA plasmids"] = source_counts.get("SEVA plasmids", 0) + len(seva_records)
                with source_pages_path.open("w", encoding="utf-8") as pages_handle:
                    for page in source_pages:
                        pages_handle.write(json.dumps(page, ensure_ascii=False, sort_keys=True) + "\n")
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO source_pages (
                        source_url, source_name, title, license, retrieved_at, provenance, text_sha256, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            page.get("source_url"),
                            page.get("source_name"),
                            page.get("title"),
                            page.get("license"),
                            page.get("retrieved_at"),
                            page.get("provenance"),
                            page.get("text_sha256"),
                            _json_dumps(page),
                        )
                        for page in source_pages
                    ],
                )
            conn.commit()

        _rewrite_records_jsonl_from_sqlite(conn, records_path)
        sqlite_counts = {
            row[0]: int(row[1])
            for row in conn.execute("SELECT source_library, COUNT(*) FROM part_records GROUP BY source_library ORDER BY COUNT(*) DESC").fetchall()
        }
        missing = {
            "source_name": 0,
            "source_url": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE source_url IS NULL OR TRIM(source_url) = ''").fetchone()[0]),
            "license": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE license IS NULL OR TRIM(license) = ''").fetchone()[0]),
            "retrieved_at": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE retrieved_at IS NULL OR TRIM(retrieved_at) = ''").fetchone()[0]),
            "provenance": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE provenance IS NULL OR TRIM(provenance) = ''").fetchone()[0]),
        }
        raw_sequence_rows = int(conn.execute("SELECT COUNT(*) FROM part_records WHERE raw_sequence_stored != 0").fetchone()[0])
        manifest = {
            "schema": SCHEMA,
            "generated_at": utc_now(),
            "runtime_root": str(root),
            "record_count": int(conn.execute("SELECT COUNT(*) FROM part_records").fetchone()[0]),
            "new_records_written_this_run": total_records,
            "sqlite_record_count": int(conn.execute("SELECT COUNT(*) FROM part_records").fetchone()[0]),
            "append_existing": append_existing,
            "igem_start_page": igem_start_page,
            "igem_end_page": igem_end_page,
            "igem_request_delay": igem_request_delay,
            "source_counts": sqlite_counts,
            "source_page_count": int(conn.execute("SELECT COUNT(*) FROM source_pages").fetchone()[0]),
            "rag_eligible_count": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE rag_eligible = 1").fetchone()[0]),
            "sequence_available_count": int(conn.execute("SELECT COUNT(*) FROM part_records WHERE sequence_available = 1").fetchone()[0]),
            "raw_sequence_stored": raw_sequence_stored or raw_sequence_rows > 0,
            "raw_sequence_rows": raw_sequence_rows,
            "missing_required_metadata": missing,
            "errors": errors,
            "outputs": {
                "records_jsonl": str(records_path),
                "source_pages_jsonl": str(source_pages_path),
                "sqlite": str(sqlite_path),
                "manifest": str(manifest_path),
                "readme": str(root / "README.md"),
            },
            "policy": {
                "source_scope": "public metadata and official catalog/search pages",
                "raw_sequences": "not stored; iGEM sequences are discarded after length/hash calculation",
                "blocked_content": "operational protocols, synthesis recipes, and sequence-edit strategies are not marked RAG-eligible",
            },
            "elapsed_seconds": round(time.time() - started, 2),
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _write_readme(root, manifest)
        return manifest
    finally:
        conn.close()


def _write_readme(root: Path, manifest: dict[str, Any]) -> None:
    text = f"""# Part Libraries

Generated at: {manifest["generated_at"]}

This directory contains public part-library metadata for construct review and future RAG. It is intentionally separate from the AMP peptide database.

## Files

- `records.jsonl`: sanitized part/plasmid metadata records.
- `part_libraries.sqlite`: indexed SQLite copy of the same records.
- `source_pages.jsonl`: official source/library information pages.
- `manifest.json`: crawl summary, source counts, errors, and policy.

## Counts

- Records: {manifest["sqlite_record_count"]}
- Sources: {json.dumps(manifest["source_counts"], ensure_ascii=False, sort_keys=True)}
- Source pages: {manifest["source_page_count"]}
- Sequence available metadata: {manifest["sequence_available_count"]}
- Raw sequences stored: {manifest["raw_sequence_stored"]}

## Policy

Raw sequences are not stored in this metadata/RAG layer. Records retain source URL, license/terms, retrieval date, and provenance. Any content flagged as protocol-like or sequence-edit-like is not marked RAG eligible.
"""
    (root / "README.md").write_text(text, encoding="utf-8")
