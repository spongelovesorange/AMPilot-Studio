from __future__ import annotations

import json
import sqlite3
import contextlib
import re
from pathlib import Path
from typing import Any

from .schemas import (
    AMPRecord,
    BioactivityRecord,
    EvidenceCard,
    IngestionRun,
    SourceAttribution,
    StabilityRecord,
    StructureRecord,
    ToxicityRecord,
    to_plain_dict,
)
from .storage import default_sqlite_path


def _json(value: Any) -> str:
    return json.dumps(to_plain_dict(value), ensure_ascii=False, sort_keys=True)


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


class AMPDataRepository:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else default_sqlite_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("PRAGMA foreign_keys = ON")
        with contextlib.suppress(sqlite3.OperationalError):
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS amp_records (
                    internal_id TEXT PRIMARY KEY,
                    sequence_hash TEXT,
                    canonical_sequence TEXT,
                    display_sequence TEXT,
                    name TEXT,
                    length INTEGER,
                    source_organism TEXT,
                    source_databases TEXT,
                    activity_labels TEXT,
                    target_contexts TEXT,
                    net_charge REAL,
                    hydrophobicity REAL,
                    kr_fraction REAL,
                    cys_count INTEGER,
                    has_bioactivity_data INTEGER DEFAULT 0,
                    has_toxicity_data INTEGER DEFAULT 0,
                    has_stability_data INTEGER DEFAULT 0,
                    has_structure INTEGER DEFAULT 0,
                    updated_at TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_amp_records_sequence_hash ON amp_records(sequence_hash);
                CREATE INDEX IF NOT EXISTS idx_amp_records_length ON amp_records(length);
                CREATE INDEX IF NOT EXISTS idx_amp_records_charge ON amp_records(net_charge);
                CREATE INDEX IF NOT EXISTS idx_amp_records_source ON amp_records(source_databases);

                CREATE VIRTUAL TABLE IF NOT EXISTS amp_records_fts USING fts5(
                    internal_id UNINDEXED,
                    name,
                    aliases,
                    source_organism,
                    activity_labels,
                    target_contexts,
                    evidence_text
                );

                CREATE TABLE IF NOT EXISTS source_attributions (
                    internal_id TEXT,
                    source_id TEXT,
                    source_record_id TEXT,
                    attribution_json TEXT NOT NULL,
                    UNIQUE(internal_id, source_id, source_record_id)
                );
                CREATE INDEX IF NOT EXISTS idx_source_attributions_source_id ON source_attributions(source_id);
                CREATE INDEX IF NOT EXISTS idx_source_attributions_source_internal ON source_attributions(source_id, internal_id);
                CREATE TABLE IF NOT EXISTS bioactivities (
                    bioactivity_id TEXT PRIMARY KEY,
                    amp_internal_id TEXT,
                    endpoint TEXT,
                    target_organism TEXT,
                    gram_status TEXT,
                    evidence_level TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_bioactivity_amp_endpoint ON bioactivities(amp_internal_id, endpoint);
                CREATE INDEX IF NOT EXISTS idx_bioactivity_amp_gram ON bioactivities(amp_internal_id, gram_status);
                CREATE TABLE IF NOT EXISTS toxicities (
                    toxicity_id TEXT PRIMARY KEY,
                    amp_internal_id TEXT,
                    endpoint TEXT,
                    evidence_level TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS stabilities (
                    stability_id TEXT PRIMARY KEY,
                    amp_internal_id TEXT,
                    endpoint TEXT,
                    evidence_level TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS structures (
                    structure_id TEXT PRIMARY KEY,
                    amp_internal_id TEXT,
                    pdb_id TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS evidence_cards (
                    evidence_id TEXT PRIMARY KEY,
                    amp_internal_id TEXT,
                    source_type TEXT,
                    evidence_level TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ingestion_runs (
                    run_id TEXT PRIMARY KEY,
                    source_id TEXT,
                    status TEXT,
                    started_at TEXT,
                    finished_at TEXT,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS datahub_migrations (
                    name TEXT PRIMARY KEY
                );
                """
            )
            # Earlier merges updated record_json but left searchable columns at
            # the first source's values. Repair only this derived projection.
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM datahub_migrations WHERE name='search_projection_v2'").fetchone():
                conn.execute("""UPDATE amp_records SET
                    name=COALESCE(json_extract(record_json,'$.name'),name),
                    source_organism=COALESCE(json_extract(record_json,'$.source_organism'),source_organism),
                    length=COALESCE(json_extract(record_json,'$.length'),length),
                    net_charge=COALESCE(json_extract(record_json,'$.computed_features.net_charge'),net_charge),
                    hydrophobicity=COALESCE(json_extract(record_json,'$.computed_features.hydrophobic_ratio'),json_extract(record_json,'$.computed_features.hydrophobic_fraction'),hydrophobicity),
                    kr_fraction=COALESCE(json_extract(record_json,'$.computed_features.KR_fraction'),kr_fraction),
                    cys_count=COALESCE(json_extract(record_json,'$.computed_features.Cys_count'),cys_count)
                    WHERE json_valid(record_json)""")
                conn.execute("INSERT INTO datahub_migrations(name) VALUES('search_projection_v2')")

    def count_records(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM amp_records").fetchone()[0])

    def source_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT source_id, COUNT(DISTINCT internal_id) AS n FROM source_attributions GROUP BY source_id"
            ).fetchall()
            for row in rows:
                source = str(row["source_id"] or "")
                if source:
                    counts[source] = int(row["n"])
            if not counts:
                for row in conn.execute("SELECT source_databases FROM amp_records"):
                    for source in _loads(row["source_databases"], []):
                        counts[str(source)] = counts.get(str(source), 0) + 1
        if any(source != "local_repository" for source in counts):
            counts.pop("local_repository", None)
        return counts

    def upsert_record(
        self,
        record: AMPRecord,
        *,
        source_attributions: list[SourceAttribution] | None = None,
        bioactivities: list[BioactivityRecord] | None = None,
        toxicities: list[ToxicityRecord] | None = None,
        stabilities: list[StabilityRecord] | None = None,
        structures: list[StructureRecord] | None = None,
        evidence_cards: list[EvidenceCard] | None = None,
        _conn: sqlite3.Connection | None = None,
        _update_fts: bool = True,
    ) -> None:
        source_attributions = source_attributions or record.source_links or []
        bioactivities = bioactivities or []
        toxicities = toxicities or []
        stabilities = stabilities or []
        structures = structures or []
        evidence_cards = evidence_cards or []
        source_ids = sorted({att.source_id for att in source_attributions if att.source_id})
        features = record.computed_features or {}
        evidence_text = " ".join(
            [
                record.name,
                " ".join(record.aliases),
                record.source_organism,
                " ".join(record.activity_labels),
                " ".join(record.target_contexts),
                " ".join(card.claim for card in evidence_cards),
            ]
        )
        conn_context = self.connect() if _conn is None else contextlib.nullcontext(_conn)
        with conn_context as conn:
            existing = conn.execute(
                "SELECT record_json, source_databases FROM amp_records WHERE internal_id = ?",
                (record.internal_id,),
            ).fetchone()
            if existing:
                old = _loads(existing["record_json"], {})
                old_sources = set(_loads(existing["source_databases"], []))
                source_ids = sorted(old_sources | set(source_ids))
                record.evidence_refs = sorted(set(old.get("evidence_refs", [])) | set(record.evidence_refs))
                record.literature_refs = sorted(set(old.get("literature_refs", [])) | set(record.literature_refs))
                record.activity_labels = sorted(set(old.get("activity_labels", [])) | set(record.activity_labels))
                record.target_contexts = sorted(set(old.get("target_contexts", [])) | set(record.target_contexts))
                record.aliases = sorted(set(old.get("aliases", [])) | set(record.aliases))
                if not record.name:
                    record.name = old.get("name", "")
                if not record.source_organism:
                    record.source_organism = old.get("source_organism", "")
                if not record.canonical_sequence:
                    record.canonical_sequence = old.get("canonical_sequence", "")
                    record.display_sequence = old.get("display_sequence", "")
                    record.sequence_hash = old.get("sequence_hash", "")
                    record.length = old.get("length", 0)
                record.computed_features = {**old.get("computed_features", {}), **record.computed_features}
                features = record.computed_features
            conn.execute(
                """
                INSERT INTO amp_records (
                    internal_id, sequence_hash, canonical_sequence, display_sequence, name, length,
                    source_organism, source_databases, activity_labels, target_contexts,
                    net_charge, hydrophobicity, kr_fraction, cys_count,
                    has_bioactivity_data, has_toxicity_data, has_stability_data, has_structure,
                    updated_at, record_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(internal_id) DO UPDATE SET
                    name=excluded.name,
                    source_organism=excluded.source_organism,
                    canonical_sequence=excluded.canonical_sequence,
                    display_sequence=excluded.display_sequence,
                    sequence_hash=excluded.sequence_hash,
                    length=excluded.length,
                    net_charge=excluded.net_charge,
                    hydrophobicity=excluded.hydrophobicity,
                    kr_fraction=excluded.kr_fraction,
                    cys_count=excluded.cys_count,
                    source_databases=excluded.source_databases,
                    activity_labels=excluded.activity_labels,
                    target_contexts=excluded.target_contexts,
                    has_bioactivity_data=MAX(amp_records.has_bioactivity_data, excluded.has_bioactivity_data),
                    has_toxicity_data=MAX(amp_records.has_toxicity_data, excluded.has_toxicity_data),
                    has_stability_data=MAX(amp_records.has_stability_data, excluded.has_stability_data),
                    has_structure=MAX(amp_records.has_structure, excluded.has_structure),
                    updated_at=excluded.updated_at,
                    record_json=excluded.record_json
                """,
                (
                    record.internal_id,
                    record.sequence_hash,
                    record.canonical_sequence,
                    record.display_sequence,
                    record.name,
                    record.length,
                    record.source_organism,
                    _json(source_ids),
                    _json(record.activity_labels),
                    _json(record.target_contexts),
                    features.get("net_charge"),
                    features.get("hydrophobic_ratio") or features.get("hydrophobic_fraction"),
                    features.get("KR_fraction"),
                    features.get("Cys_count"),
                    1 if bioactivities else 0,
                    1 if toxicities else 0,
                    1 if stabilities else 0,
                    1 if structures else 0,
                    record.updated_at,
                    _json(record),
                ),
            )
            if _update_fts:
                conn.execute("DELETE FROM amp_records_fts WHERE internal_id = ?", (record.internal_id,))
                conn.execute(
                    "INSERT INTO amp_records_fts (internal_id, name, aliases, source_organism, activity_labels, target_contexts, evidence_text) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        record.internal_id,
                        record.name,
                        " ".join(record.aliases),
                        record.source_organism,
                        " ".join(record.activity_labels),
                        " ".join(record.target_contexts),
                        evidence_text,
                    ),
                )
            for att in source_attributions:
                conn.execute(
                    "INSERT OR IGNORE INTO source_attributions (internal_id, source_id, source_record_id, attribution_json) VALUES (?, ?, ?, ?)",
                    (record.internal_id, att.source_id, att.source_record_id, _json(att)),
                )
            for item in bioactivities:
                conn.execute(
                    "INSERT OR REPLACE INTO bioactivities (bioactivity_id, amp_internal_id, endpoint, target_organism, gram_status, evidence_level, record_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (item.bioactivity_id, item.amp_internal_id, item.endpoint, item.target_organism, item.gram_status, item.evidence_level, _json(item)),
                )
            for item in toxicities:
                conn.execute(
                    "INSERT OR REPLACE INTO toxicities (toxicity_id, amp_internal_id, endpoint, evidence_level, record_json) VALUES (?, ?, ?, ?, ?)",
                    (item.toxicity_id, item.amp_internal_id, item.endpoint, item.evidence_level, _json(item)),
                )
            for item in stabilities:
                conn.execute(
                    "INSERT OR REPLACE INTO stabilities (stability_id, amp_internal_id, endpoint, evidence_level, record_json) VALUES (?, ?, ?, ?, ?)",
                    (item.stability_id, item.amp_internal_id, item.endpoint, item.evidence_level, _json(item)),
                )
            for item in structures:
                conn.execute(
                    "INSERT OR REPLACE INTO structures (structure_id, amp_internal_id, pdb_id, record_json) VALUES (?, ?, ?, ?)",
                    (item.structure_id, item.amp_internal_id, item.pdb_id, _json(item)),
                )
            for card in evidence_cards:
                conn.execute(
                    "INSERT OR REPLACE INTO evidence_cards (evidence_id, amp_internal_id, source_type, evidence_level, record_json) VALUES (?, ?, ?, ?, ?)",
                    (
                        card.evidence_id,
                        record.internal_id,
                        card.source_type,
                        card.evidence_level,
                        _json(card),
                    ),
                )

    def upsert_many(
        self,
        payloads: list[tuple[AMPRecord, dict[str, list[Any]]]],
        *,
        rebuild_fts: bool = True,
    ) -> None:
        with self.connect() as conn:
            for record, related in payloads:
                self.upsert_record(
                    record,
                    source_attributions=related.get("source_attributions", []),
                    bioactivities=related.get("bioactivities", []),
                    toxicities=related.get("toxicities", []),
                    stabilities=related.get("stabilities", []),
                    structures=related.get("structures", []),
                    evidence_cards=related.get("evidence_cards", []),
                    _conn=conn,
                    _update_fts=False,
                )
            if rebuild_fts:
                self.rebuild_fts(_conn=conn)

    def rebuild_fts(self, *, _conn: sqlite3.Connection | None = None) -> None:
        conn_context = self.connect() if _conn is None else contextlib.nullcontext(_conn)
        with conn_context as conn:
            conn.execute("DELETE FROM amp_records_fts")
            conn.execute(
                """
                INSERT INTO amp_records_fts (
                    internal_id, name, aliases, source_organism, activity_labels, target_contexts, evidence_text
                )
                SELECT
                    internal_id,
                    COALESCE(name, ''),
                    '',
                    COALESCE(source_organism, ''),
                    COALESCE(activity_labels, ''),
                    COALESCE(target_contexts, ''),
                    COALESCE(name, '') || ' ' || COALESCE(source_organism, '') || ' ' ||
                    COALESCE(activity_labels, '') || ' ' || COALESCE(target_contexts, '')
                FROM amp_records
                """
            )

    def save_ingestion_run(self, run: IngestionRun) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ingestion_runs (run_id, source_id, status, started_at, finished_at, record_json) VALUES (?, ?, ?, ?, ?, ?)",
                (run.run_id, run.source_id, run.status, run.started_at, run.finished_at, _json(run)),
            )

    def status(self) -> dict[str, Any]:
        with self.connect() as conn:
            record_count = int(conn.execute("SELECT COUNT(*) FROM amp_records").fetchone()[0])
            unique_sequences = int(conn.execute("SELECT COUNT(DISTINCT sequence_hash) FROM amp_records WHERE sequence_hash != ''").fetchone()[0])
            bio = int(conn.execute("SELECT COUNT(*) FROM bioactivities").fetchone()[0])
            tox = int(conn.execute("SELECT COUNT(*) FROM toxicities").fetchone()[0])
            stability = int(conn.execute("SELECT COUNT(*) FROM stabilities").fetchone()[0])
            structures = int(conn.execute("SELECT COUNT(*) FROM structures").fetchone()[0])
            last_run = conn.execute("SELECT record_json FROM ingestion_runs ORDER BY started_at DESC LIMIT 1").fetchone()
        last_run_payload = _loads(last_run["record_json"], {}) if last_run else None
        if last_run_payload:
            warnings = list(last_run_payload.get("warnings", []) or [])
            errors = list(last_run_payload.get("errors", []) or [])
            last_run_payload["warning_count"] = len(warnings)
            last_run_payload["error_count"] = len(errors)
            last_run_payload["warnings"] = warnings[:10]
            last_run_payload["errors"] = errors[:10]
        return {
            "initialized": True,
            "db_path": str(self.db_path),
            "record_count": record_count,
            "unique_sequence_count": unique_sequences,
            "records_with_bioactivity_data": bio,
            "records_with_toxicity_data": tox,
            "records_with_stability_data": stability,
            "records_with_structure_data": structures,
            "source_counts": self.source_counts(),
            "last_ingestion_run": last_run_payload,
            "index_status": "ready",
        }

    def get_record(self, internal_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT record_json FROM amp_records WHERE internal_id = ?", (internal_id,)).fetchone()
            if not row:
                return None
            payload = _loads(row["record_json"], {})
            payload["source_attributions"] = [
                _loads(item["attribution_json"], {})
                for item in conn.execute("SELECT attribution_json FROM source_attributions WHERE internal_id = ?", (internal_id,))
            ]
            payload["bioactivities"] = [
                _loads(item["record_json"], {})
                for item in conn.execute("SELECT record_json FROM bioactivities WHERE amp_internal_id = ?", (internal_id,))
            ]
            payload["toxicities"] = [
                _loads(item["record_json"], {})
                for item in conn.execute("SELECT record_json FROM toxicities WHERE amp_internal_id = ?", (internal_id,))
            ]
            payload["stabilities"] = [
                _loads(item["record_json"], {})
                for item in conn.execute("SELECT record_json FROM stabilities WHERE amp_internal_id = ?", (internal_id,))
            ]
            payload["structures"] = [
                _loads(item["record_json"], {})
                for item in conn.execute("SELECT record_json FROM structures WHERE amp_internal_id = ?", (internal_id,))
            ]
            payload["evidence_cards"] = [
                _loads(item["record_json"], {})
                for item in conn.execute("SELECT record_json FROM evidence_cards WHERE amp_internal_id = ?", (internal_id,))
            ]
        return payload

    def search(self, filters: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        q = str(filters.get("q") or "").strip()
        if q:
            # Keep the FTS match inside SQL: materializing the first 500 IDs
            # previously truncated counts and made later pages impossible.
            terms = q.split()[:20]
            def phrase(term):
                return '"' + term.replace('"', '""') + '"*'
            def variants(term):
                split=re.fullmatch(r"([A-Za-z]{2,})(\d+)",term)
                return "("+phrase(term)+" OR "+phrase(split[1]+" "+split[2])+")" if split else phrase(term)
            fts_query = " AND ".join(variants(term) for term in terms)
            clauses.append("(internal_id IN (SELECT internal_id FROM amp_records_fts WHERE amp_records_fts MATCH ?) OR internal_id = ?)")
            params.extend([fts_query, q])
        source = str(filters.get("source") or "").strip().lower()
        if source:
            clauses.append("EXISTS (SELECT 1 FROM json_each(source_databases) WHERE LOWER(value)=?)")
            params.append(source)
        for key, column in [
            ("length_min", "length"),
            ("charge_min", "net_charge"),
            ("hydrophobicity_min", "hydrophobicity"),
            ("kr_min", "kr_fraction"),
            ("cys_count_min", "cys_count"),
        ]:
            value = filters.get(key)
            if value not in (None, ""):
                clauses.append(f"{column} >= ?")
                params.append(float(value))
        for key, column in [
            ("length_max", "length"),
            ("charge_max", "net_charge"),
            ("hydrophobicity_max", "hydrophobicity"),
            ("kr_max", "kr_fraction"),
            ("cys_count_max", "cys_count"),
        ]:
            value = filters.get(key)
            if value not in (None, ""):
                clauses.append(f"{column} <= ?")
                params.append(float(value))
        if filters.get("has_toxicity_data") is True:
            clauses.append("has_toxicity_data = 1")
        if filters.get("has_stability_data") is True:
            clauses.append("has_stability_data = 1")
        if filters.get("has_structure") is True:
            clauses.append("has_structure = 1")
        if filters.get("has_bioactivity_data") is True:
            clauses.append("has_bioactivity_data = 1")
        if filters.get("has_mic_data") is True:
            clauses.append("EXISTS (SELECT 1 FROM bioactivities b WHERE b.amp_internal_id=amp_records.internal_id AND LOWER(b.endpoint) IN ('mic','mic_um','minimum inhibitory concentration'))")
        for key,column in (("source_organism","source_organism"),("activity_label","activity_labels")):
            value=str(filters.get(key) or "").strip().lower()
            if value:
                clauses.append(f"LOWER({column}) LIKE ?")
                params.append("%"+value+"%")
        gram_status=str(filters.get("gram_status") or "").strip().lower()
        if gram_status:
            clauses.append("EXISTS (SELECT 1 FROM bioactivities b WHERE b.amp_internal_id=amp_records.internal_id AND LOWER(b.gram_status)=?)")
            params.append(gram_status)
        target = str(filters.get("target") or "").strip().lower()
        if target:
            clauses.append("LOWER(target_contexts) LIKE ?")
            params.append(f"%{target}%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        page = max(1, int(filters.get("page") or 1))
        page_size = max(1, min(int(filters.get("page_size") or 25), 100))
        offset = (page - 1) * page_size
        sort_columns={"name":"name COLLATE NOCASE","length":"sort_length","net_charge":"net_charge","updated":"updated_at"}
        sort_key=str(filters.get("sort_by") or "")
        direction="DESC" if filters.get("sort_direction")=="desc" else "ASC"
        order=(sort_columns[sort_key]+" "+direction+", internal_id ASC") if sort_key in sort_columns else "CASE WHEN sort_length BETWEEN 12 AND 60 THEN 0 WHEN sort_length >= 5 THEN 1 ELSE 2 END, sort_length ASC, name ASC, internal_id ASC"
        if sort_key == "name":
            order="CASE WHEN LOWER(TRIM(name)) IN ('','undefined','unknown','null','n/a') OR name IS NULL THEN 1 ELSE 0 END, "+order
        with self.connect() as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM amp_records{where}", params).fetchone()[0])
            rows = conn.execute(
                f"""
                SELECT
                    record_json,
                    source_databases,
                    has_toxicity_data,
                    has_stability_data,
                    has_structure,
                    has_bioactivity_data,
                    COALESCE(CAST(json_extract(record_json, '$.computed_features.length') AS INTEGER), length) AS sort_length
                FROM amp_records{where}
                ORDER BY {order}
                LIMIT ? OFFSET ?
                """,
                params + [page_size, offset],
            ).fetchall()
        results = []
        for row in rows:
            item = _loads(row["record_json"], {})
            item["_source_databases"] = _loads(row["source_databases"], [])
            item["_availability"] = {
                "bioactivity": bool(row["has_bioactivity_data"]),
                "toxicity": bool(row["has_toxicity_data"]),
                "stability": bool(row["has_stability_data"]),
                "structure": bool(row["has_structure"]),
            }
            results.append(item)
        return results, total

    def all_sequences(self, limit: int = 50000) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT internal_id, canonical_sequence, name, source_databases, length FROM amp_records WHERE canonical_sequence != '' LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [
            {
                "internal_id": row["internal_id"],
                "canonical_sequence": row["canonical_sequence"],
                "name": row["name"],
                "source_databases": _loads(row["source_databases"], []),
                "length": row["length"],
            }
            for row in rows
        ]
