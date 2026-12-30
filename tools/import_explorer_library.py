"""Import the curated drug / trial / literature explorers as a structured index.

The three HTML files are read as inert text: the payload `<script>` elements are
base64+gzip (or plain JSON) and nothing in the page is ever executed.

What this builds is deliberately *not* a second copy of the corpus. Every row here
carries the `doc_id` of the research-corpus document it describes -- a drug's Roche
IRI, `trialtrove:<id>`, `patent:<id>`, `doi:<id>` -- so the curated fields (class,
phase, outcome, topic, and the reasons 48 drugs were excluded) become an index over
documents this deployment already holds, and the abstracts and full records keep
living in exactly one place.

Usage:
    python tools/import_explorer_library.py \
        AMP_Drug_Explorer.html AMP_Trial_Explorer.html AMP_Literature_Explorer.html \
        data/amp_database/explorer/library.sqlite
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA_NAME = "ampilot_curated_library_v1"

SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE drugs(
  id INTEGER PRIMARY KEY, acc TEXT UNIQUE, doc_id TEXT NOT NULL, label TEXT NOT NULL,
  kept INTEGER NOT NULL, drop_reason TEXT, klass TEXT, sub TEXT, source TEXT,
  phase TEXT, phase_short TEXT, rank INTEGER, status TEXT, mw REAL, smiles TEXT,
  comment TEXT, patent_count INTEGER, row_json TEXT, search_text TEXT);
CREATE INDEX drug_kept ON drugs(kept, status);

CREATE TABLE drug_facets(drug_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL);
CREATE INDEX drug_facet_lookup ON drug_facets(field, value);
CREATE INDEX drug_facet_owner ON drug_facets(drug_id);

CREATE TABLE patents(
  id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, office TEXT, title TEXT,
  companies TEXT, published TEXT, year INTEGER);
CREATE TABLE drug_patents(drug_id INTEGER NOT NULL, patent_id TEXT NOT NULL);
CREATE INDEX drug_patent_lookup ON drug_patents(patent_id);
CREATE INDEX drug_patent_owner ON drug_patents(drug_id);

CREATE TABLE trials(
  id INTEGER PRIMARY KEY, acc TEXT UNIQUE, doc_id TEXT NOT NULL, tid TEXT NOT NULL,
  title TEXT, phase TEXT, phase_short TEXT, rank INTEGER, status TEXT,
  status_kind TEXT, outcome TEXT, outcome_kind TEXT, started TEXT, completed TEXT,
  modified TEXT, start_year INTEGER, objective TEXT, design TEXT,
  row_json TEXT, search_text TEXT);
CREATE INDEX trial_year ON trials(start_year);
CREATE INDEX trial_state ON trials(status_kind, outcome_kind);

CREATE TABLE trial_facets(trial_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL);
CREATE INDEX trial_facet_lookup ON trial_facets(field, value);
CREATE INDEX trial_facet_owner ON trial_facets(trial_id);

CREATE TABLE papers(
  id INTEGER PRIMARY KEY, acc TEXT UNIQUE, doc_id TEXT NOT NULL, title TEXT,
  journal TEXT, date TEXT, year INTEGER, doi TEXT, pmid TEXT, author_count INTEGER,
  abstract_chars INTEGER, preprint TEXT, published_doi TEXT, row_json TEXT,
  search_text TEXT);
CREATE INDEX paper_year ON papers(year);
CREATE INDEX paper_journal ON papers(journal);

CREATE TABLE paper_facets(paper_id INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL);
CREATE INDEX paper_facet_lookup ON paper_facets(field, value);
CREATE INDEX paper_facet_owner ON paper_facets(paper_id);
"""

# Fields whose values are lists of plain strings, kept as facet rows so the page can
# count them without re-parsing free text. The names are the curator's own.
DRUG_LISTS = ("types", "origin", "moa", "treats", "targets",
              "licensor", "licensee", "orgs", "brands", "related", "emtree")
TRIAL_LISTS = ("sponsors", "indications", "keywords", "ep_primary", "ep_other",
               "biomarkers", "countries", "nct", "drug_labels")


def _script(text: str, script_id: str) -> str:
    found = re.search(r'<script id="%s"[^>]*>(.*?)</script>' % re.escape(script_id), text, re.S)
    if not found:
        raise ValueError(f"No <script id={script_id!r}> payload in this file")
    return found.group(1).strip()


def _decode(blob: str) -> Any:
    """A payload is either plain JSON or one gzip member in base64."""
    if blob[:1] in "{[":
        return json.loads(blob)
    return json.loads(gzip.decompress(base64.b64decode(blob)))


def _year(value: Any) -> int | None:
    text = str(value or "")[:4]
    return int(text) if text.isdigit() else None


def _facets(rows: list[tuple], owner: int, record: dict, fields: tuple[str, ...]) -> None:
    for field in fields:
        values = record.get(field) or []
        if not isinstance(values, list):
            raise ValueError(f"Expected a list for {field!r}")
        for value in dict.fromkeys(str(v).strip() for v in values if str(v).strip()):
            rows.append((owner, field, value))


def _import_drugs(db: sqlite3.Connection, source: Path) -> dict[str, Any]:
    data = _decode(_script(source.read_text(), "payload"))
    if set(data) != {"kept", "dropped", "patents", "meta"}:
        raise ValueError("Unknown drug payload schema")
    reasons = data["meta"]["drop_reasons"]
    labels = data["meta"]["drop_labels"]
    if set(reasons) != set(labels):
        raise ValueError("Drop reasons and their labels disagree")
    facets: list[tuple] = []
    links: list[tuple] = []
    referenced: set[str] = set()
    next_id = 0
    for kept, records in ((1, data["kept"]), (0, data["dropped"])):
        for record in records:
            if not (record.get("label") and record.get("iri")):
                raise ValueError("A drug record has no label or no source document")
            reason = str(record.get("reason") or "")
            if bool(kept) == bool(reason):
                raise ValueError("A drug is either kept or carries one exclusion reason")
            if reason and reason not in reasons:
                raise ValueError(f"Unexplained exclusion reason {reason!r}")
            next_id += 1
            patents = [str(p).strip() for p in (record.get("patents") or []) if str(p).strip()]
            referenced.update(patents)
            db.execute(
                "INSERT INTO drugs VALUES(" + ",".join("?" * 19) + ")",
                (next_id, record.get("acc") or f"AMPD-{next_id:03d}", record["iri"],
                 record["label"], kept, reason or None, record.get("klass") or "",
                 record.get("sub") or "", record.get("source_short") or "",
                 record.get("phase") or "", record.get("phase_short") or "",
                 record.get("rank"), record.get("status") or "", record.get("mw"),
                 record.get("smiles") or "", record.get("comment") or "",
                 len(set(patents)),
                 json.dumps(record, ensure_ascii=False, separators=(",", ":")),
                 str(record.get("hay") or "").casefold()))
            _facets(facets, next_id, record, DRUG_LISTS)
            links.extend((next_id, patent) for patent in dict.fromkeys(patents))
    described = 0
    for identifier, patent in data["patents"].items():
        office = re.match(r"^[A-Za-z]+", identifier)
        db.execute("INSERT INTO patents VALUES(?,?,?,?,?,?,?)",
                   (identifier, "patent:" + identifier, office.group(0) if office else "",
                    patent.get("title") or "",
                    "; ".join(patent.get("companyNames") or []),
                    patent.get("publicationDate") or "", _year(patent.get("publicationDate"))))
        described += 1
    db.executemany("INSERT INTO drug_facets VALUES(?,?,?)", facets)
    db.executemany("INSERT INTO drug_patents VALUES(?,?)", links)
    return {"kept": len(data["kept"]), "dropped": len(data["dropped"]),
            "drop_reasons": reasons, "drop_labels": labels,
            "patent_ids_referenced": len(referenced), "patents_described": described}


def _import_trials(db: sqlite3.Connection, source: Path) -> dict[str, Any]:
    data = _decode(_script(source.read_text(), "payload"))
    if set(data) != {"trials"}:
        raise ValueError("Unknown trial payload schema")
    facets: list[tuple] = []
    drugs: list[tuple] = []
    for position, record in enumerate(data["trials"], start=1):
        if not record.get("tid"):
            raise ValueError("A trial record has no upstream id")
        db.execute("INSERT INTO trials VALUES(" + ",".join("?" * 20) + ")",
                   (position, record.get("acc") or f"AMPT-{position:03d}",
                    "trialtrove:" + str(record["tid"]), str(record["tid"]),
                    record.get("title") or "", record.get("phase") or "",
                    record.get("phase_short") or "", record.get("rank"),
                    record.get("status") or "", record.get("status_kind") or "",
                    record.get("outcome") or "", record.get("outcome_kind") or "none",
                    record.get("started") or "", record.get("completed") or "",
                    record.get("modified") or "", _year(record.get("started")),
                    record.get("objective") or "", record.get("design") or "",
                    json.dumps(record, ensure_ascii=False, separators=(",", ":")),
                    str(record.get("hay") or "").casefold()))
        _facets(facets, position, record, TRIAL_LISTS)
        for entry in record.get("drugs") or []:
            drugs.append((position, "drug", str(entry.get("acc") or "")))
            if entry.get("role"):
                facets.append((position, "drug_role", str(entry["role"])))
    db.executemany("INSERT INTO trial_facets VALUES(?,?,?)", facets + drugs)
    return {"total": len(data["trials"]),
            "with_start_date": sum(1 for r in data["trials"] if r.get("started")),
            "with_outcome": sum(1 for r in data["trials"] if r.get("outcome"))}


def _import_papers(db: sqlite3.Connection, source: Path) -> dict[str, Any]:
    text = source.read_text()
    index = _decode(_script(text, "idx"))
    expected = {"rows", "journals", "authors", "types", "terms", "topics", "chunk",
                "groups", "noise_types"}
    if set(index) != expected:
        raise ValueError("Unknown literature payload schema")
    # The detail payload is chunked: one gzip member per line, `chunk` rows each. The
    # page decodes them lazily; here they are read only for the identifiers the index
    # does not carry (the corpus doc_id, the preprint's published version).
    chunks = _script(text, "det").split("\n")
    rows = index["rows"]
    if len(chunks) != -(-len(rows) // index["chunk"]):
        raise ValueError("Literature detail chunks do not cover the index")
    journals, authors, types, terms = (index["journals"], index["authors"],
                                       index["types"], index["terms"])
    topics, groups = index["topics"], index["groups"]
    noise = set(index["noise_types"])
    facets: list[tuple] = []
    undated = 0
    for number, chunk in enumerate(chunks):
        details = json.loads(gzip.decompress(base64.b64decode(chunk)))
        for offset, detail in enumerate(details):
            position = number * index["chunk"] + offset
            row = rows[position]
            if len(row) != 12 or len(detail) != 5:
                raise ValueError("Invalid literature record")
            title, journal, date, author_ids, doi, pmid, type_ids, topic_mask, \
                term_ids, abstract_chars, trials, group_mask = row
            if not (0 <= journal < len(journals)):
                raise ValueError("A paper cites a journal that is not in the payload")
            if not detail[2]:
                raise ValueError("A paper has no source document id")
            undated += 0 if date else 1
            names = [authors[a] for a in dict.fromkeys(author_ids)]
            indexed = [str(terms[i][1]) for i in dict.fromkeys(term_ids)]
            # The same haystack the curator's own page searches: title, authors,
            # journal, identifiers and index terms. Abstracts are not in it -- they
            # live in the corpus, and the note on the page says where to ask for them.
            db.execute("INSERT INTO papers VALUES(" + ",".join("?" * 15) + ")",
                       (position + 1, f"AMPL-{position + 1:05d}", detail[2], title,
                        journals[journal], date or "", _year(date), doi or "",
                        str(pmid or ""), len(author_ids), abstract_chars,
                        detail[3] or "", detail[4] or "",
                        json.dumps(row, ensure_ascii=False, separators=(",", ":")),
                        " ".join([str(title or ""), journals[journal], *names, *indexed,
                                  str(doi or ""), str(pmid or ""),
                                  *(str(t) for t in trials)]).casefold()))
            paper = position + 1
            for bit, topic in enumerate(topics):
                if topic_mask >> bit & 1:
                    facets.append((paper, "topic", topic))
            for bit, group in enumerate(groups):
                if group_mask >> bit & 1:
                    facets.append((paper, "group", group))
            for author in names:
                facets.append((paper, "author", author))
            # An Emtree term arrives as [category, name]; the category is kept in the
            # field so "the drug terms this paper was indexed under" stays answerable.
            for term in dict.fromkeys(term_ids):
                category, name = terms[term]
                facets.append((paper, "term:" + str(category), str(name)))
            # The upstream type strings include bookkeeping ("English Abstract",
            # "Research Support, ..."), which the curator excludes from the facet but
            # keeps on the record. The same split is kept here.
            for kind in dict.fromkeys(type_ids):
                facets.append((paper, "noise_type" if types[kind] in noise else "type",
                               types[kind]))
            for trial in dict.fromkeys(str(t) for t in trials):
                facets.append((paper, "trial", trial))
    db.executemany("INSERT INTO paper_facets VALUES(?,?,?)", facets)
    return {"total": len(rows), "journals": len(journals), "authors": len(authors),
            "terms": len(terms), "term_categories": sorted({str(t[0]) for t in terms}),
            "topics": topics, "groups": groups,
            "undated": undated, "chunk": index["chunk"]}


def build(drug: str, trial: str, literature: str, destination: str) -> dict[str, Any]:
    sources = {"drugs": Path(drug), "trials": Path(trial), "papers": Path(literature)}
    target = Path(destination)
    if target.exists():
        raise ValueError("Refusing to overwrite an existing library; back it up and build a new one.")
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target)
    try:
        db.executescript(SCHEMA)
        counts = {"drugs": _import_drugs(db, sources["drugs"]),
                  "trials": _import_trials(db, sources["trials"]),
                  "papers": _import_papers(db, sources["papers"])}
        manifest = {
            "schema": SCHEMA_NAME,
            "sources": {name: {"source_name": path.name,
                               "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                        for name, path in sources.items()},
            "counts": counts,
        }
        db.execute("INSERT INTO metadata VALUES(?,?)",
                   ("manifest", json.dumps(manifest, ensure_ascii=False)))
        db.commit()
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("The library did not survive its own integrity check")
    except BaseException:
        db.close()
        target.unlink(missing_ok=True)
        raise
    db.close()
    manifest["library_sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("drug")
    parser.add_argument("trial")
    parser.add_argument("literature")
    parser.add_argument("destination")
    arguments = parser.parse_args()
    print(json.dumps(build(arguments.drug, arguments.trial, arguments.literature,
                           arguments.destination), ensure_ascii=False, indent=2)[:4000])
