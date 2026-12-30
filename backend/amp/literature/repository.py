from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from amp.data_quality.literature_audit import extract_claim_cards, normalize_literature_records
from amp.data_quality.validators import to_plain
from runtime.project_paths import runtime_root


def default_literature_db_path() -> Path:
    root = runtime_root() / "knowledge"
    root.mkdir(parents=True, exist_ok=True)
    return root / "literature.sqlite"


def _plain(value: Any) -> Any:
    return to_plain(value)


def _json(value: Any) -> str:
    return json.dumps(_plain(value), ensure_ascii=False, sort_keys=True)


def _tokens(query: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9_.:/-]+", str(query or "").lower()) if token]


class LiteratureRepository:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or default_literature_db_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS literature_records (
                    literature_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    doi TEXT NOT NULL DEFAULT '',
                    pmid TEXT NOT NULL DEFAULT '',
                    pmcid TEXT NOT NULL DEFAULT '',
                    year TEXT NOT NULL DEFAULT '',
                    journal TEXT NOT NULL DEFAULT '',
                    abstract TEXT NOT NULL DEFAULT '',
                    citation TEXT NOT NULL DEFAULT '',
                    license TEXT NOT NULL DEFAULT 'metadata_only',
                    retrieved_at TEXT NOT NULL DEFAULT '',
                    provenance TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_literature_title ON literature_records(title);
                CREATE INDEX IF NOT EXISTS idx_literature_doi ON literature_records(doi);
                CREATE INDEX IF NOT EXISTS idx_literature_pmid ON literature_records(pmid);
                CREATE INDEX IF NOT EXISTS idx_literature_year ON literature_records(year);

                CREATE TABLE IF NOT EXISTS literature_source_attributions (
                    literature_id TEXT NOT NULL,
                    source_name TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    license TEXT NOT NULL DEFAULT '',
                    retrieved_at TEXT NOT NULL DEFAULT '',
                    provenance TEXT NOT NULL DEFAULT '',
                    doi TEXT NOT NULL DEFAULT '',
                    pmid TEXT NOT NULL DEFAULT '',
                    pmcid TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (literature_id, source_name, source_url, doi, pmid, pmcid),
                    FOREIGN KEY (literature_id) REFERENCES literature_records(literature_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS claim_cards (
                    claim_id TEXT PRIMARY KEY,
                    claim_text TEXT NOT NULL DEFAULT '',
                    subject_type TEXT NOT NULL DEFAULT '',
                    subject_ref TEXT NOT NULL DEFAULT '',
                    predicate TEXT NOT NULL DEFAULT '',
                    object TEXT NOT NULL DEFAULT '',
                    evidence_level TEXT NOT NULL DEFAULT '',
                    source_name TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    citation TEXT NOT NULL DEFAULT '',
                    curation_status TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_claim_cards_source ON claim_cards(source_name);
                CREATE INDEX IF NOT EXISTS idx_claim_cards_subject ON claim_cards(subject_type, subject_ref);
                """
            )

    def replace(self, literature_records: Iterable[Any], claim_cards: Iterable[Any]) -> dict[str, Any]:
        records = [_plain(record) for record in literature_records]
        claims = [_plain(card) for card in claim_cards]
        with self._connect() as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM literature_source_attributions")
            conn.execute("DELETE FROM literature_records")
            conn.execute("DELETE FROM claim_cards")
            for record in records:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO literature_records (
                        literature_id, title, doi, pmid, pmcid, year, journal,
                        abstract, citation, license, retrieved_at, provenance, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.get("literature_id", ""),
                        record.get("title", ""),
                        record.get("doi", ""),
                        record.get("pmid", ""),
                        record.get("pmcid", ""),
                        record.get("year", ""),
                        record.get("journal", ""),
                        record.get("abstract", ""),
                        record.get("citation", ""),
                        record.get("license", ""),
                        record.get("retrieved_at", ""),
                        record.get("provenance", ""),
                        _json(record),
                    ),
                )
                for attribution in record.get("source_attributions", []) or []:
                    if not isinstance(attribution, dict):
                        continue
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO literature_source_attributions (
                            literature_id, source_name, source_url, license, retrieved_at,
                            provenance, doi, pmid, pmcid, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            record.get("literature_id", ""),
                            attribution.get("source_name", ""),
                            attribution.get("source_url", ""),
                            attribution.get("license", ""),
                            attribution.get("retrieved_at", ""),
                            attribution.get("provenance", ""),
                            attribution.get("doi", ""),
                            attribution.get("pmid", ""),
                            attribution.get("pmcid", ""),
                            _json(attribution),
                        ),
                    )
            for claim in claims:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO claim_cards (
                        claim_id, claim_text, subject_type, subject_ref, predicate, object,
                        evidence_level, source_name, source_url, citation, curation_status,
                        payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        claim.get("claim_id", ""),
                        claim.get("claim_text", ""),
                        claim.get("subject_type", ""),
                        claim.get("subject_ref", ""),
                        claim.get("predicate", ""),
                        claim.get("object", ""),
                        claim.get("evidence_level", ""),
                        claim.get("source_name", ""),
                        claim.get("source_url", ""),
                        claim.get("citation", ""),
                        claim.get("curation_status", ""),
                        _json(claim),
                    ),
                )
        return self.status()

    def status(self) -> dict[str, Any]:
        with self._connect() as conn:
            records = conn.execute("SELECT COUNT(*) AS c FROM literature_records").fetchone()["c"]
            claims = conn.execute("SELECT COUNT(*) AS c FROM claim_cards").fetchone()["c"]
            sources = conn.execute(
                """
                SELECT source_name, COUNT(*) AS c
                FROM literature_source_attributions
                GROUP BY source_name
                ORDER BY source_name
                """
            ).fetchall()
        return {
            "schema": "ampilot_literature_repository_status_v1",
            "db_path": str(self.path),
            "literature_record_count": int(records or 0),
            "claim_card_count": int(claims or 0),
            "source_counts": {str(row["source_name"] or "unknown"): int(row["c"] or 0) for row in sources},
        }

    def search(self, query: str = "", limit: int = 50, *, include_claims: bool = True, page: int = 1) -> dict[str, Any]:
        limit = max(1, min(int(limit or 50), 500))
        page = max(1, int(page or 1))
        offset = (page - 1) * limit
        tokens = _tokens(query)
        with self._connect() as conn:
            record_rows = conn.execute("SELECT payload_json FROM literature_records").fetchall()
            claim_rows = conn.execute("SELECT payload_json FROM claim_cards").fetchall() if include_claims else []
        records = [json.loads(row["payload_json"]) for row in record_rows]
        claims = [json.loads(row["payload_json"]) for row in claim_rows]

        def matches(row: dict[str, Any]) -> bool:
            if not tokens:
                return True
            haystack = _json(row).lower()
            return all(token in haystack for token in tokens)

        matched_records = [row for row in records if matches(row)]
        matched_claims = [row for row in claims if matches(row)]
        return {
            "schema": "ampilot_literature_repository_search_v1",
            "query": query,
            "page": page,
            "page_size": limit,
            "literature_records": matched_records[offset : offset + limit],
            "claim_cards": matched_claims[offset : offset + limit],
            "total_records": len(records),
            "total_claim_cards": len(claims),
            "matching_records": len(matched_records),
            "matching_claim_cards": len(matched_claims),
            "db_path": str(self.path),
        }


def build_literature_database(manifest: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    records = normalize_literature_records(manifest)
    claim_cards, issues = extract_claim_cards(records, manifest)
    repository = LiteratureRepository(db_path)
    status = repository.replace(records, claim_cards)
    return {
        **status,
        "literature_records": [record.as_dict() for record in records],
        "claim_cards": [card.as_dict() for card in claim_cards],
        "issues": [issue.as_dict() for issue in issues],
    }
