"""The curated index over the documents this deployment already holds.

The drug, trial and literature explorers are a curation pass over the same records
as the research corpus: every row here carries the `doc_id` of the corpus document
it describes, so a phase, a topic or an exclusion reason can be read off a curated
field instead of guessed from the record's prose. Nothing is stored twice -- the
abstracts and full records stay in the corpus, and this index points at them.

Where the two disagree, the curated set is the smaller one and says why: 48 of the
291 drug records were excluded as not antibacterial, with the reason kept per drug.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from runtime.project_paths import repo_root

SCHEMA = "ampilot_curated_library_v1"
KINDS = ("paper", "drug", "trial", "patent")

_CACHE: dict[Path, "CuratedLibrary"] = {}
_LOCK = threading.Lock()


def library_path() -> Path:
    override = os.getenv("AMPILOT_CURATED_LIBRARY")
    if override:
        return Path(override).expanduser()
    return repo_root() / "data" / "amp_database" / "explorer" / "library.sqlite"


def get_library() -> "CuratedLibrary | None":
    """The curated index, or None where this deployment does not carry one."""
    path = library_path()
    if not path.exists():
        return None
    resolved = path.resolve()
    with _LOCK:
        cached = _CACHE.get(resolved)
        stamp = (resolved.stat().st_mtime_ns, resolved.stat().st_size)
        if cached is None or cached.stamp != stamp:
            cached = CuratedLibrary(resolved)
            _CACHE[resolved] = cached
        return cached


def _rows(db: sqlite3.Connection, sql: str, *args) -> list[dict[str, Any]]:
    return [{"label": row[0], "count": row[1]} for row in db.execute(sql, args) if row[0] != ""]


class CuratedLibrary:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.stamp = (self.path.stat().st_mtime_ns, self.path.stat().st_size)
        receipt = json.loads(self.path.with_suffix(".manifest.json").read_text())
        if hashlib.sha256(self.path.read_bytes()).hexdigest() != receipt.get("library_sha256"):
            raise ValueError("Curated library checksum mismatch; restore the verified snapshot.")
        with self.connect() as db:
            self.manifest = json.loads(db.execute(
                "SELECT value FROM metadata WHERE key='manifest'").fetchone()[0])
        if self.manifest.get("schema") != SCHEMA:
            raise ValueError("Unsupported curated library schema")
        if any(receipt.get(key) != value for key, value in self.manifest.items()):
            raise ValueError("Curated library manifest mismatch")
        self.counts = self.manifest["counts"]

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path.as_uri() + "?mode=ro&immutable=1", uri=True)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    # ---------------------------------------------------------------- overview

    def overview(self) -> dict[str, Any]:
        with self.connect() as db:
            return {
                "status": "ready",
                "schema": SCHEMA,
                "papers": self._papers(db),
                "drugs": self._drugs(db),
                "trials": self._trials(db),
                "patents": self._patents(db),
                "links": self._links(db),
                "curation": {
                    "sources": [{"name": entry["source_name"],
                                 "sha256": entry["source_sha256"][:16]}
                                for entry in self.manifest["sources"].values()],
                    "note": ("Curated by the collection's author over the same documents this "
                             "deployment holds. Every row points at its corpus document; the "
                             "excluded drugs keep the reason they were excluded."),
                },
            }

    def _papers(self, db: sqlite3.Connection) -> dict[str, Any]:
        counts = self.counts["papers"]
        total = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        return {
            "total": total,
            "journals": counts["journals"],
            "authors": counts["authors"],
            "terms": counts["terms"],
            "undated": counts["undated"],
            "with_abstract": db.execute(
                "SELECT COUNT(*) FROM papers WHERE abstract_chars>0").fetchone()[0],
            "median_authors": db.execute(
                "SELECT author_count FROM papers ORDER BY author_count "
                "LIMIT 1 OFFSET ?", (total // 2,)).fetchone()[0],
            "years": _rows(db, "SELECT CAST(year AS TEXT), COUNT(*) FROM papers "
                               "WHERE year IS NOT NULL GROUP BY year ORDER BY year"),
            "topics": _rows(db, "SELECT value, COUNT(*) FROM paper_facets WHERE field='topic' "
                                "GROUP BY value ORDER BY 2 DESC"),
            # A paper usually sits under several topics, so the labels outnumber the
            # papers. The count travels with them so the chart cannot be read as shares.
            "topic_labels": db.execute(
                "SELECT COUNT(*) FROM paper_facets WHERE field='topic'").fetchone()[0],
            "groups": _rows(db, "SELECT value, COUNT(*) FROM paper_facets WHERE field='group' "
                                "GROUP BY value ORDER BY 2 DESC"),
            "top_journals": _rows(db, "SELECT journal, COUNT(*) FROM papers GROUP BY journal "
                                      "ORDER BY 2 DESC LIMIT 10"),
            "top_terms": _rows(db, "SELECT value, COUNT(*) FROM paper_facets "
                                   "WHERE field='term:drug' GROUP BY value "
                                   "ORDER BY 2 DESC LIMIT 10"),
        }

    def _drugs(self, db: sqlite3.Connection) -> dict[str, Any]:
        kept = db.execute("SELECT COUNT(*) FROM drugs WHERE kept=1").fetchone()[0]
        # The curator's four status values, in the order a reader asks about them.
        states = dict(db.execute("SELECT status, COUNT(*) FROM drugs WHERE kept=1 GROUP BY status"))
        top = [dict(row) for row in db.execute(
            "SELECT label, acc, sub, phase, phase_short, status, patent_count FROM drugs "
            "WHERE kept=1 AND patent_count>0 ORDER BY patent_count DESC, label LIMIT 8")]
        excluded = [{"reason": row[0], "count": row[1],
                     "label": self.counts["drugs"]["drop_labels"].get(row[0], row[0]),
                     "why": self.counts["drugs"]["drop_reasons"].get(row[0], "")}
                    for row in db.execute(
                        "SELECT drop_reason, COUNT(*) FROM drugs WHERE kept=0 "
                        "GROUP BY drop_reason ORDER BY 2 DESC")]
        return {
            "total": kept,
            "excluded_total": db.execute("SELECT COUNT(*) FROM drugs WHERE kept=0").fetchone()[0],
            "excluded": excluded,
            "pipeline": {"launched": states.get("launched", 0),
                         "in_development": states.get("active", 0),
                         "discontinued": states.get("discontinued", 0),
                         "not_reported": states.get("unknown", 0)},
            "phases": _rows(db, "SELECT phase_short, COUNT(*) FROM drugs WHERE kept=1 "
                                "GROUP BY phase_short ORDER BY 2 DESC LIMIT 10"),
            "peptide_drugs": db.execute(
                "SELECT COUNT(*) FROM drugs WHERE kept=1 AND klass='肽类'").fetchone()[0],
            "classes": _rows(db, "SELECT klass, COUNT(*) FROM drugs WHERE kept=1 "
                                 "GROUP BY klass ORDER BY 2 DESC"),
            "subclasses": _rows(db, "SELECT sub, COUNT(*) FROM drugs WHERE kept=1 AND sub<>'' "
                                    "GROUP BY sub ORDER BY 2 DESC LIMIT 12"),
            "subclass_count": db.execute(
                "SELECT COUNT(DISTINCT sub) FROM drugs WHERE kept=1 AND sub<>''").fetchone()[0],
            "classified": db.execute(
                "SELECT COUNT(*) FROM drugs WHERE kept=1 AND sub<>''").fetchone()[0],
            "origins": _rows(db, "SELECT value, COUNT(*) FROM drug_facets "
                                 "JOIN drugs ON drugs.id=drug_facets.drug_id "
                                 "WHERE field='origin' AND kept=1 GROUP BY value ORDER BY 2 DESC"),
            "indications": _rows(db, "SELECT value, COUNT(*) FROM drug_facets "
                                     "JOIN drugs ON drugs.id=drug_facets.drug_id "
                                     "WHERE field='treats' AND kept=1 GROUP BY value "
                                     "ORDER BY 2 DESC LIMIT 10"),
            "sources": _rows(db, "SELECT source, COUNT(*) FROM drugs WHERE kept=1 "
                                 "GROUP BY source ORDER BY 2 DESC"),
            "with_patents": db.execute(
                "SELECT COUNT(*) FROM drugs WHERE kept=1 AND patent_count>0").fetchone()[0],
            "patent_total": db.execute("SELECT COUNT(*) FROM patents").fetchone()[0],
            "top_by_patents": top,
        }

    def _trials(self, db: sqlite3.Connection) -> dict[str, Any]:
        outcomes = dict(db.execute("SELECT outcome_kind, COUNT(*) FROM trials GROUP BY outcome_kind"))
        return {
            "total": db.execute("SELECT COUNT(*) FROM trials").fetchone()[0],
            "phases": _rows(db, "SELECT phase_short, COUNT(*) FROM trials GROUP BY phase_short "
                                "ORDER BY 2 DESC"),
            "statuses": _rows(db, "SELECT status, COUNT(*) FROM trials GROUP BY status "
                                  "ORDER BY 2 DESC"),
            "outcomes": [{"label": key, "count": value} for key, value
                         in sorted(outcomes.items(), key=lambda item: -item[1])],
            "years": _rows(db, "SELECT CAST(start_year AS TEXT), COUNT(*) FROM trials "
                               "WHERE start_year IS NOT NULL GROUP BY start_year "
                               "ORDER BY start_year"),
            "with_start_date": db.execute(
                "SELECT COUNT(*) FROM trials WHERE started<>''").fetchone()[0],
            "with_outcome": db.execute(
                "SELECT COUNT(*) FROM trials WHERE outcome<>''").fetchone()[0],
            "countries": _rows(db, "SELECT value, COUNT(*) FROM trial_facets WHERE field='countries' "
                                   "GROUP BY value ORDER BY 2 DESC LIMIT 10"),
            "with_countries": db.execute(
                "SELECT COUNT(DISTINCT trial_id) FROM trial_facets "
                "WHERE field='countries'").fetchone()[0],
            "indications": _rows(db, "SELECT value, COUNT(*) FROM trial_facets "
                                     "WHERE field='indications' GROUP BY value "
                                     "ORDER BY 2 DESC LIMIT 10"),
            "sponsors": _rows(db, "SELECT value, COUNT(*) FROM trial_facets WHERE field='sponsors' "
                                  "GROUP BY value ORDER BY 2 DESC LIMIT 8"),
        }

    def _patents(self, db: sqlite3.Connection) -> dict[str, Any]:
        return {
            "total": db.execute("SELECT COUNT(*) FROM patents").fetchone()[0],
            "offices": _rows(db, "SELECT office, COUNT(*) FROM patents GROUP BY office "
                                 "ORDER BY 2 DESC"),
            "years": _rows(db, "SELECT CAST(year AS TEXT), COUNT(*) FROM patents "
                               "WHERE year IS NOT NULL GROUP BY year ORDER BY year"),
            "top_companies": _rows(db, "SELECT companies, COUNT(*) FROM patents "
                                       "WHERE companies<>'' GROUP BY companies "
                                       "ORDER BY 2 DESC LIMIT 8"),
        }

    def _links(self, db: sqlite3.Connection) -> dict[str, Any]:
        """What actually joins the collections, counted rather than asserted."""
        return {
            "drugs_with_patents": db.execute(
                "SELECT COUNT(*) FROM drugs WHERE kept=1 AND patent_count>0").fetchone()[0],
            "trial_drug_links": db.execute(
                "SELECT COUNT(*) FROM trial_facets WHERE field='drug' AND value<>''").fetchone()[0],
            "trials_naming_a_drug": db.execute(
                "SELECT COUNT(DISTINCT trial_id) FROM trial_facets "
                "WHERE field='drug' AND value<>''").fetchone()[0],
            "clinical_papers": db.execute(
                "SELECT COUNT(*) FROM paper_facets WHERE field='group' AND value='临床试验'"
            ).fetchone()[0],
            "papers_citing_a_trial": db.execute(
                "SELECT COUNT(DISTINCT paper_id) FROM paper_facets "
                "WHERE field='trial'").fetchone()[0],
        }

    # ------------------------------------------------------------------ browse

    _BROWSE = {
        "paper": ("papers", "search_text",
                  "id, acc, doc_id, title, journal, date, year, doi, pmid, author_count, "
                  "abstract_chars, preprint, published_doi"),
        "drug": ("drugs", "search_text",
                 "id, acc, doc_id, label, kept, drop_reason, klass, sub, source, phase, "
                 "phase_short, status, mw, patent_count"),
        "trial": ("trials", "search_text",
                  "id, acc, doc_id, tid, title, phase_short, status, status_kind, outcome, "
                  "outcome_kind, started, completed, start_year"),
        "patent": ("patents", "title || ' ' || companies || ' ' || id",
                   "id, doc_id, office, title, companies, published, year"),
    }
    _ORDER = {"paper": "year DESC, id", "drug": "kept DESC, patent_count DESC, id",
              "trial": "start_year IS NULL, start_year DESC, id", "patent": "year DESC, id"}
    # Which curated fields a caller may narrow a listing by. Anything else is refused
    # rather than silently ignored, so a filter that does nothing cannot look like one
    # that does.
    FILTERS = {
        "paper": {"year": "year=?", "topic": "id IN (SELECT paper_id FROM paper_facets "
                                             "WHERE field='topic' AND value=?)",
                  "group": "id IN (SELECT paper_id FROM paper_facets "
                           "WHERE field='group' AND value=?)",
                  "journal": "journal=?"},
        "drug": {"status": "status=?", "klass": "klass=?", "sub": "sub=?",
                 "kept": "kept=?", "has_patents": "patent_count>0"},
        "trial": {"phase": "phase_short=?", "status": "status=?", "outcome": "outcome_kind=?",
                  "year": "start_year=?",
                  "country": "id IN (SELECT trial_id FROM trial_facets "
                             "WHERE field='countries' AND value=?)"},
        "patent": {"office": "office=?", "year": "year=?"},
    }

    # What a listing offers to narrow by, with the count behind each choice. The page
    # builds its filter controls from this, so a control can never offer a value the
    # data does not have.
    _OPTIONS = {
        "paper": (("topic", "SELECT value, COUNT(*) FROM paper_facets WHERE field='topic' "
                            "GROUP BY value ORDER BY 2 DESC"),
                  ("group", "SELECT value, COUNT(*) FROM paper_facets WHERE field='group' "
                            "GROUP BY value ORDER BY 2 DESC"),
                  ("year", "SELECT CAST(year AS TEXT), COUNT(*) FROM papers "
                           "WHERE year IS NOT NULL GROUP BY year ORDER BY year DESC")),
        "drug": (("status", "SELECT status, COUNT(*) FROM drugs WHERE kept=1 GROUP BY status "
                            "ORDER BY 2 DESC"),),
        "trial": (("phase", "SELECT phase_short, COUNT(*) FROM trials GROUP BY phase_short "
                            "ORDER BY 2 DESC"),
                  ("status", "SELECT status, COUNT(*) FROM trials GROUP BY status ORDER BY 2 DESC"),
                  ("outcome", "SELECT outcome_kind, COUNT(*) FROM trials GROUP BY outcome_kind "
                              "ORDER BY 2 DESC"),
                  ("country", "SELECT value, COUNT(*) FROM trial_facets WHERE field='countries' "
                              "GROUP BY value ORDER BY 2 DESC LIMIT 25")),
        "patent": (("office", "SELECT office, COUNT(*) FROM patents WHERE office<>'' "
                              "GROUP BY office ORDER BY 2 DESC"),),
    }

    def filter_options(self, kind: str) -> dict[str, list[dict[str, Any]]]:
        if kind not in self._OPTIONS:
            raise ValueError("Unknown collection")
        with self.connect() as db:
            return {field: _rows(db, sql) for field, sql in self._OPTIONS[kind]}

    def browse(self, kind: str, *, q: str = "", page: int = 1, page_size: int = 24,
               filters: dict[str, str] | None = None) -> dict[str, Any]:
        if kind not in self._BROWSE:
            raise ValueError("Unknown collection")
        table, haystack, columns = self._BROWSE[kind]
        where, params = [], []
        for term in [t for t in re.findall(r"[^\W_]+", str(q).casefold(), re.UNICODE)
                     if len(t) > 1][:6]:
            where.append(f"{haystack} LIKE ? ESCAPE '\\'")
            params.append("%" + term.replace("\\", "\\\\").replace("%", "\\%")
                          .replace("_", "\\_") + "%")
        selected = dict(filters or {})
        # The drug catalogue is the 243 the curator kept; the 48 excluded records are a
        # deliberate second view, reached by asking for them, never mixed into the first.
        if kind == "drug" and "kept" not in selected:
            selected["kept"] = 1
        for key, value in selected.items():
            if key not in self.FILTERS[kind]:
                raise ValueError(f"This collection cannot be filtered by {key!r}")
            clause = self.FILTERS[kind][key]
            where.append(clause)
            if "?" in clause:
                params.append(int(value) if clause.endswith("=?") and str(value).isdigit()
                              else value)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        page_size = max(1, min(int(page_size), 60))
        page = max(1, int(page))
        with self.connect() as db:
            total = db.execute(f"SELECT COUNT(*) FROM {table}{clause}", params).fetchone()[0]
            rows = db.execute(
                f"SELECT {columns} FROM {table}{clause} ORDER BY {self._ORDER[kind]} "
                "LIMIT ? OFFSET ?", [*params, page_size, (page - 1) * page_size]).fetchall()
            records = [dict(row) for row in rows]
            for record in records:
                record["facets"] = self._record_facets(db, kind, record.get("id"))
        return {"kind": kind, "total": total, "page": page, "page_size": page_size,
                "records": records}

    _FACET_TABLE = {"paper": ("paper_facets", "paper_id"), "drug": ("drug_facets", "drug_id"),
                    "trial": ("trial_facets", "trial_id")}
    # Facets worth showing on a list row. The long tails -- every author, every Emtree
    # term -- are on the record itself, not in a listing.
    _LIST_FACETS = {"paper": ("topic", "group"), "drug": ("treats", "origin"),
                    "trial": ("countries", "indications")}

    def _record_facets(self, db: sqlite3.Connection, kind: str, owner: Any) -> dict[str, list[str]]:
        if kind not in self._FACET_TABLE or owner is None:
            return {}
        table, column = self._FACET_TABLE[kind]
        wanted = self._LIST_FACETS[kind]
        out: dict[str, list[str]] = {field: [] for field in wanted}
        for row in db.execute(
                f"SELECT field, value FROM {table} WHERE {column}=? AND field IN "
                f"({','.join('?' * len(wanted))})", (owner, *wanted)):
            out[row["field"]].append(row["value"])
        return {field: values[:6] for field, values in out.items() if values}

    _DOC_TABLES = (("papers", "paper", "acc"), ("drugs", "drug", "acc"),
                   ("trials", "trial", "acc"), ("patents", "patent", "id"))

    def record_for_doc(self, doc_id: str) -> tuple[str, dict[str, Any]] | tuple[None, None]:
        """The curated record describing one corpus document, if there is one."""
        with self.connect() as db:
            for table, kind, key in self._DOC_TABLES:
                row = db.execute(f"SELECT {key} AS accession FROM {table} WHERE doc_id=?",
                                 (doc_id,)).fetchone()
                if row is not None:
                    return kind, self.record(kind, row["accession"])
        return None, None

    def record(self, kind: str, accession: str) -> dict[str, Any] | None:
        """One curated record, with every facet it carries."""
        if kind not in self._BROWSE:
            raise ValueError("Unknown collection")
        table = self._BROWSE[kind][0]
        key = "id" if kind == "patent" else "acc"
        with self.connect() as db:
            row = db.execute(f"SELECT * FROM {table} WHERE {key}=?", (accession,)).fetchone()
            if row is None:
                return None
            record = {k: row[k] for k in row.keys() if k not in ("row_json", "search_text")}
            if "row_json" in row.keys() and row["row_json"]:
                record["curated"] = json.loads(row["row_json"])
            if kind in self._FACET_TABLE:
                facet_table, column = self._FACET_TABLE[kind]
                facets: dict[str, list[str]] = {}
                for entry in db.execute(f"SELECT field, value FROM {facet_table} "
                                        f"WHERE {column}=? ORDER BY field, value",
                                        (row["id"],)):
                    facets.setdefault(entry["field"], []).append(entry["value"])
                record["facets"] = facets
            if kind == "drug":
                # Every patent the record cites, in its own order. A cited number the
                # curated set holds no record for still appears -- as the number -- so
                # the list length matches the count on the row rather than quietly
                # dropping the ones without a title.
                record["patents"] = [dict(patent) for patent in db.execute(
                    "SELECT drug_patents.patent_id AS id, patents.doc_id, patents.office, "
                    "patents.title, patents.companies, patents.published, patents.year "
                    "FROM drug_patents LEFT JOIN patents ON patents.id=drug_patents.patent_id "
                    "WHERE drug_id=? ORDER BY drug_patents.rowid", (row["id"],))]
        return record
