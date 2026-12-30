"""The knowledge library: one hub over the collections AMPilot already holds.

The collections are not separate products. The sequence catalogue is the same one the
AMP Database page serves, and the papers, drugs, trials and patents are the same
documents research search answers from. What this module adds is the curated index
over those documents -- the collection author's own class, phase, outcome, topic and
exclusion fields -- so the page can state a figure that was recorded rather than one
guessed from a record's prose.

Every number returned is computed at read time from the local snapshots. None is
copied from a source page, so a figure cannot silently stay stale when the data moves.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from amp.datahub.curated_library import KINDS, get_library, library_path
from amp.literature.semantic_corpus import TYPES, corpus_root, get_corpus
from runtime.project_paths import repo_root

router = APIRouter(prefix="/api/library", tags=["knowledge-library"])

CATALOG = "data/amp_database/explorer/catalog.sqlite"
# The curated index covers four of these. The others are in the corpus only, and are
# browsed straight from it.
BROWSABLE = ("paper", "trial", "drug", "patent", "gene", "protein", "protein_sequence")
PAGE_MAX = 60
MATCH_CAP = 600
_LOCK = threading.Lock()
_OVERVIEW: dict[str, Any] = {}


def _catalog_path() -> Path:
    return repo_root() / CATALOG


def _catalog_connection():
    path = _catalog_path()
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _signature() -> tuple:
    """Every snapshot's identity, so a cached overview cannot outlive its data."""
    parts = []
    for path in (_catalog_path(), corpus_root() / "corpus.sqlite", library_path()):
        try:
            stat = path.stat()
            parts.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            parts.append((str(path), 0, 0))
    return tuple(parts)


def _sequence_overview() -> dict[str, Any]:
    db = _catalog_connection()
    if db is None:
        return {"status": "unavailable",
                "note": "The sequence catalogue is not present in this deployment."}
    try:
        db.row_factory = sqlite3.Row
        total, wet, with_hc50 = db.execute(
            "SELECT COUNT(*), SUM(wet=1), SUM(hc50 IS NOT NULL) FROM peptides").fetchone()
        organisms = db.execute("SELECT COUNT(DISTINCT organism) FROM targets").fetchone()[0]
        bins = db.execute(
            "SELECT CASE WHEN length<=10 THEN '1-10' WHEN length<=20 THEN '11-20' "
            "WHEN length<=30 THEN '21-30' WHEN length<=40 THEN '31-40' "
            "WHEN length<=50 THEN '41-50' ELSE '>50' END AS bin, COUNT(*) AS n "
            "FROM peptides GROUP BY bin").fetchall()
        order = ["1-10", "11-20", "21-30", "31-40", "41-50", ">50"]
        counts = {row["bin"]: row["n"] for row in bins}
        try:
            manifest = json.loads(db.execute(
                "SELECT value FROM metadata WHERE key='manifest'").fetchone()[0])
            meta = manifest.get("meta") or {}
        except (TypeError, ValueError, sqlite3.Error):
            meta = {}
        top = db.execute(
            "SELECT organism, COUNT(*) AS n FROM targets GROUP BY organism "
            "ORDER BY n DESC LIMIT 10").fetchall()
        # The catalogue's own curated fields say which organism a reading was against
        # and how it stains; the genus classifier is the fallback for a reading that
        # carries neither.
        from amp.tools.organism_classes import reading_class
        spectrum: dict[str, int] = {}
        for row in db.execute("SELECT detail_json FROM peptides WHERE detail_json IS NOT NULL"):
            try:
                entries = (json.loads(row["detail_json"]) or {}).get("mic") or []
            except (TypeError, ValueError):
                continue
            for entry in entries:
                if not entry.get("uM") or str(entry.get("cen") or "").strip():
                    continue
                key = reading_class(entry)
                spectrum[key] = spectrum.get(key, 0) + 1
        labels = {"gram_negative": "Gram-negative", "gram_positive": "Gram-positive",
                  "fungus": "Fungi", "human_cell_line": "Human cell lines", "other": "Unclassified"}
        return {
            "status": "ready", "total": total, "mic_records": meta.get("mic_records"),
            "organisms": organisms, "measured": wet or 0, "with_hc50": with_hc50 or 0,
            "length_bins": [{"label": label, "count": counts.get(label, 0)} for label in order],
            "top_organisms": [{"label": r["organism"], "count": r["n"]} for r in top],
            "sources": [{"label": tag, "count": count} for tag, count
                        in zip(meta.get("tags") or [], meta.get("tag_counts") or [])],
            # Real sequences for the page's own backdrop. A decorative field made of
            # invented letters would be the one thing on this page that is not data.
            "sample_sequences": [row["sequence"] for row in db.execute(
                "SELECT sequence FROM peptides WHERE wet=1 AND length BETWEEN 12 AND 26 "
                "AND sequence IS NOT NULL ORDER BY id LIMIT 90")],
            "readings": sum(spectrum.values()),
            "spectrum": [{"label": labels.get(key, key), "count": count, "key": key}
                         for key, count in sorted(spectrum.items(), key=lambda item: -item[1])],
        }
    finally:
        db.close()


def _corpus_counts() -> dict[str, Any]:
    """What the corpus itself holds, and where each paper was imported from.

    These are the documents behind the curated index. The two totals differ on
    purpose -- the curated set is a pass over this one -- so both are reported rather
    than one being quietly presented as the other.
    """
    try:
        corpus = get_corpus()
    except Exception as exc:
        return {"status": "unavailable", "note": str(exc)[:300]}
    with corpus.connect() as db:
        kinds = {row["kind"]: row["n"] for row in db.execute(
            "SELECT kind, COUNT(DISTINCT doc_id) AS n FROM chunks GROUP BY kind")}
        sources = [{"label": row["source"], "count": row["n"]} for row in db.execute(
            "SELECT source, COUNT(DISTINCT doc_id) AS n FROM chunks WHERE kind='paper' "
            "GROUP BY source ORDER BY n DESC LIMIT 8")]
    return {"status": "ready",
            "documents": {kind: kinds.get(kind, 0) for kind in TYPES if kinds.get(kind)},
            "paper_sources": sources,
            "snapshot_sha256": corpus.manifest.get("chunks_sha256", "")[:16],
            "imported_at": corpus.manifest.get("imported_at")}


@router.get("/overview")
def library_overview() -> dict[str, Any]:
    """Counts and distributions for every collection, from the local snapshots.

    Scanning the catalogue's MIC readings takes a few seconds, so the result is held
    until one of the snapshots changes on disk.
    """
    signature = _signature()
    with _LOCK:
        if _OVERVIEW.get("signature") == signature:
            return _OVERVIEW["payload"]
    corpus = _corpus_counts()
    library = get_library()
    documents = library.overview() if library is not None else {
        "status": "uncurated",
        "note": ("This deployment holds the documents but not the curated index over "
                 "them, so only document counts are shown."),
    }
    documents["corpus"] = corpus
    payload = {
        "schema": "ampilot_library_overview_v2",
        "sequences": _sequence_overview(),
        "documents": documents,
        "note": ("Every count is read from this deployment's own snapshots at request time. "
                 "The sequence catalogue is the one a design run checks novelty against and "
                 "the documents are the ones research search retrieves; the curated fields "
                 "are an index over those same documents, not a second copy of them."),
    }
    with _LOCK:
        _OVERVIEW["signature"], _OVERVIEW["payload"] = signature, payload
    return payload


def _excerpts(doc_ids: list[str]) -> dict[str, str]:
    """The opening passage of each document, for the listing's preview line."""
    if not doc_ids:
        return {}
    try:
        corpus = get_corpus()
    except Exception:
        return {}
    with corpus.connect() as db:
        rows = db.execute(
            "SELECT doc_id, text FROM chunks WHERE chunk_index=0 AND doc_id IN "
            f"({','.join('?' * len(doc_ids))})", doc_ids).fetchall()
    return {row["doc_id"]: (row["text"] or "")[:420] for row in rows}


def _document_row(row: sqlite3.Row, original: dict[str, Any]) -> dict[str, Any]:
    return {"doc_id": row["doc_id"], "title": row["title"] or row["doc_id"],
            "kind": row["kind"], "source": row["source"], "chunks": row["n_chunks"],
            "date": original.get("date"), "journal": original.get("journal"),
            "doi": original.get("doi"), "excerpt": (row["text"] or "")[:420]}


def _curated_listing(library, kind: str, q: str, page: int, page_size: int,
                     filters: dict[str, str]) -> dict[str, Any]:
    try:
        listing = library.browse(kind, q=q, page=page, page_size=page_size, filters=filters)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    excerpts = _excerpts([record["doc_id"] for record in listing["records"]])
    for record in listing["records"]:
        record["excerpt"] = excerpts.get(record["doc_id"], "")
        record["in_corpus"] = record["doc_id"] in excerpts
    listing.update(
        query=q, filters=filters, curated=True, total_is_a_floor=False,
        options=library.filter_options(kind),
        matching="curated fields" if (q or filters) else "newest first",
        note=("Searched over the curated index: titles, names, journals, authors, index "
              "terms and identifiers. The count is exact. Abstract-level relevance is a "
              "different question -- ask it as a research question in the workspace, which "
              "retrieves over the same documents."))
    return listing


@router.get("/documents")
def library_documents(
    kind: str = Query(..., description="Which collection to browse."),
    q: str = Query("", max_length=200),
    page: int = Query(1, ge=1, le=400),
    page_size: int = Query(24, ge=1, le=PAGE_MAX),
    year: int | None = Query(None, ge=1900, le=2100),
    topic: str = Query("", max_length=80),
    group: str = Query("", max_length=80),
    phase: str = Query("", max_length=40),
    status: str = Query("", max_length=40),
    outcome: str = Query("", max_length=20),
    country: str = Query("", max_length=60),
    office: str = Query("", max_length=8),
    kept: int | None = Query(None, ge=0, le=1,
                             description="Drugs only: 1 for the curated catalogue, 0 for the "
                                         "records the curator excluded."),
) -> dict[str, Any]:
    """One page of records, newest first, narrowed by keyword or a curated field.

    For the four curated collections this reads the curated index and the count is
    exact. For the rest it falls back to the corpus's own full-text index, where a
    wide keyword is capped and the count is reported as a floor.
    """
    if kind not in BROWSABLE:
        raise HTTPException(400, "Unknown collection.")
    library = get_library()
    requested = {"year": year, "topic": topic, "group": group, "phase": phase,
                 "status": status, "outcome": outcome, "country": country, "office": office,
                 "kept": kept}
    filters = {key: value for key, value in requested.items() if value not in (None, "")}
    if library is not None and kind in KINDS:
        return _curated_listing(library, kind, q, page, page_size, filters)
    if filters:
        raise HTTPException(400, "This collection has no curated fields to filter by.")
    try:
        corpus = get_corpus()
    except Exception as exc:
        raise HTTPException(503, "The research corpus is unavailable: " + str(exc)[:200])
    terms = [t for t in re.findall(r"[^\W_]+", q.casefold(), re.UNICODE) if len(t) > 1][:8]
    offset = (page - 1) * page_size
    capped = False
    with corpus.connect() as db:
        if terms:
            match = " AND ".join('"' + t.replace('"', '""') + '"' for t in terms)
            ids = [r["doc_id"] for r in db.execute(
                "SELECT DISTINCT chunks.doc_id FROM corpus_fts JOIN chunks "
                "ON chunks.row_id=corpus_fts.rowid WHERE corpus_fts MATCH ? AND chunks.kind=? "
                "ORDER BY bm25(corpus_fts,3.0,1.0) LIMIT 601", (match, kind))]
            # Reporting the cap as a total would invent a count. Say it is a floor.
            capped = len(ids) > MATCH_CAP
            ids = ids[:MATCH_CAP]
            total = len(ids)
            selected = ids[offset:offset + page_size]
            rows = []
            for doc in selected:
                row = db.execute("SELECT * FROM chunks WHERE doc_id=? ORDER BY chunk_index LIMIT 1",
                                 (doc,)).fetchone()
                if row:
                    rows.append(row)
        else:
            total = db.execute("SELECT COUNT(DISTINCT doc_id) FROM chunks WHERE kind=?",
                               (kind,)).fetchone()[0]
            rows = db.execute(
                "SELECT * FROM chunks WHERE kind=? AND chunk_index=0 "
                "ORDER BY json_extract(original_json,'$.date') DESC, doc_id LIMIT ? OFFSET ?",
                (kind, page_size, offset)).fetchall()
        records = [_document_row(row, json.loads(row["original_json"])) for row in rows]
    return {"kind": kind, "total": total, "total_is_a_floor": capped, "page": page,
            "page_size": page_size, "records": records, "query": q, "curated": False,
            "matching": "keyword" if terms else "newest first",
            "note": ((f"A keyword lookup over the imported passages. More than {MATCH_CAP} "
                      "documents match, so the count shown is a floor, not a total. It ranks "
                      "nothing: for relevance, ask a research question in the workspace."
                      if capped else
                      "A keyword lookup over the imported passages. It ranks nothing: for "
                      "relevance, ask a research question in the workspace instead.") if terms else
                     "Listed newest first by the date in the imported record.")}


@router.get("/documents/{doc_id:path}")
def library_document(doc_id: str) -> dict[str, Any]:
    """One document: its curated record where there is one, and its imported passages."""
    library = get_library()
    kind, curated = (library.record_for_doc(doc_id) if library is not None else (None, None))
    passages: list[sqlite3.Row] = []
    corpus = None
    try:
        corpus = get_corpus()
    except Exception as exc:
        if curated is None:
            raise HTTPException(503, "The research corpus is unavailable: " + str(exc)[:200])
    if corpus is not None:
        with corpus.connect() as db:
            passages = db.execute("SELECT * FROM chunks WHERE doc_id=? ORDER BY chunk_index",
                                  (doc_id,)).fetchall()
    if not passages and curated is None:
        raise HTTPException(404, "That document is not in this snapshot.")
    if not passages:
        # A curated row whose document this snapshot does not carry. Saying so is the
        # honest answer; inventing passages from the curated fields would not be.
        return {"doc_id": doc_id, "kind": kind, "title": curated.get("title") or curated.get("label"),
                "curated": curated, "passages": [],
                "note": ("This record is in the curated index, but the imported corpus "
                         "snapshot does not carry its document, so there are no passages "
                         "to show.")}
    public = [corpus.public_chunk(row) for row in passages]
    first = public[0]
    return {"doc_id": doc_id, "title": first["title"], "kind": kind or first["source_type"],
            "source": first["source_name"], "source_url": first["source_url"],
            "year": first["year"], "limitation": first["limitation"],
            "curated": curated,
            "passages": [{"index": row["chunk_index"], "text": row["text"]} for row in passages],
            "provenance": first["provenance"],
            "note": "Imported excerpts, shown in their stored order. Not the publisher's full text."}
