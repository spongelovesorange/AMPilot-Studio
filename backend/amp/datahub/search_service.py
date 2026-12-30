from __future__ import annotations

from functools import lru_cache
from typing import Any

from .deduplication import dedup_level, identity_fraction
from .ingestion_service import AMPDataIngestionService
from .normalization import normalize_sequence
from .repository import AMPDataRepository
from .schemas import to_plain_dict
from .source_registry import source_registry_dict
from amp.analysis.deterministic_profile import build_sequence_review_profiles


def _round_or_none(value: Any, digits: int = 3) -> float | None:
    try:
        if value is None or value == "":
            return None
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _value_from_rule(profile: dict[str, Any], key: str) -> Any:
    item = profile.get(key, {}) if isinstance(profile, dict) else {}
    if isinstance(item, dict):
        return item.get("value")
    return None


def _method_from_rule(profile: dict[str, Any], key: str, fallback: str) -> str:
    """The method the value was computed by, as the profile itself states it.

    rule_methods used to hold its own copies of these sentences, and they drifted: this record
    published 4.55 -- the Bjellqvist Henderson-Hasselbalch charge at pH 7.4 -- under
    "Approximate net charge from residue counts at pH 7", which is a different convention (it
    gives 5 for the same peptide) at a different pH. Correcting the profile's own wording left
    this second copy behind, still wrong, on a public record. Read from the producer instead,
    so one value and its method cannot disagree again.
    """
    item = profile.get(key, {}) if isinstance(profile, dict) else {}
    if isinstance(item, dict):
        stated = str(item.get("method") or "").strip()
        assumption = str(item.get("assumption") or "").strip()
        if stated:
            return stated + (" " + assumption if assumption else "")
    return fallback


def _sequence_properties(record: dict[str, Any]) -> dict[str, Any]:
    canonical = str(record.get("canonical_sequence") or "")
    display = str(record.get("display_sequence") or canonical)
    flags = _public_curation_flags(record.get("curation_flags", []) or [])
    if not canonical:
        return {
            "certainty": "metadata_only",
            "sequence_policy": "raw_sequence_hidden_by_default",
            "flags": flags,
        }
    profiles = build_sequence_review_profiles(canonical)
    deterministic = profiles.get("deterministic_profile", {})
    rule = profiles.get("rule_computed_profile", {})
    return {
        "certainty": "sequence_deterministic_and_rule_computed",
        "sequence_policy": "raw_sequence_hidden_by_default",
        "display_length": len(display),
        "canonical_length": int(deterministic.get("sequence_length") or len(canonical)),
        "sequence_hash": deterministic.get("sequence_hash", record.get("sequence_hash", "")),
        "residue_counts": deterministic.get("residue_counts", {}),
        "amino_acid_composition": deterministic.get("amino_acid_composition", {}),
        "basic_residue_count": deterministic.get("basic_residue_count", 0),
        "acidic_residue_count": deterministic.get("acidic_residue_count", 0),
        "lys_arg_count": deterministic.get("lys_arg_count", 0),
        "cys_count": deterministic.get("cys_count", 0),
        "aromatic_residue_count": deterministic.get("aromatic_residue_count", 0),
        "hydrophobic_residue_count": deterministic.get("hydrophobic_residue_count", 0),
        "molecular_weight_da": _round_or_none(_value_from_rule(rule, "estimated_molecular_weight"), 2),
        "estimated_net_charge_ph7": _round_or_none(_value_from_rule(rule, "estimated_net_charge_at_ph"), 3),
        "estimated_pi": _round_or_none(_value_from_rule(rule, "estimated_pI"), 2),
        "gravy": _round_or_none(_value_from_rule(rule, "gravy"), 3),
        "hydrophobicity_index": _round_or_none(_value_from_rule(rule, "hydrophobicity_index"), 3),
        "aliphatic_index": _round_or_none(_value_from_rule(rule, "aliphatic_index"), 2),
        "sequence_complexity": _round_or_none(_value_from_rule(rule, "sequence_complexity"), 3),
        "rule_methods": {
            "molecular_weight_da": _method_from_rule(
                rule, "molecular_weight_da",
                "Residue mass sum minus water for peptide bonds using local residue mass table."),
            # The key still says ph7 because it is a published field name; the method string
            # now states the pH the number was actually computed at.
            "estimated_net_charge_ph7": _method_from_rule(
                rule, "estimated_net_charge_at_ph",
                "Approximate net charge; termini and modifications are approximate."),
            "estimated_pi": _method_from_rule(
                rule, "estimated_pI", "Local approximation, not an experimentally measured pI."),
            "gravy": _method_from_rule(
                rule, "gravy", "Mean residue hydrophobicity using the local sequence utility table."),
        },
        "not_claimed": profiles.get("not_claimed", []),
        "flags": flags,
    }


def _public_curation_flags(flags: list[Any]) -> list[str]:
    public: list[str] = []
    for flag in flags or []:
        text = str(flag or "")
        if not text:
            continue
        public.append(text.replace("canonical_sequence", "canonical_string"))
    return public


def _public_record(record: dict[str, Any], *, include_sequence: bool = False) -> dict[str, Any]:
    features = record.get("computed_features", {}) or {}
    sequence_properties = _sequence_properties(record)
    sources = record.get("_source_databases") or [row.get("source_id") for row in (record.get("source_attributions") or record.get("source_links", [])) if isinstance(row, dict)]
    sources = [source for source in sources if source]
    if any(source != "local_repository" for source in sources):
        sources = [source for source in sources if source != "local_repository"]
    public = {
        "internal_id": record.get("internal_id", ""),
        "name": record.get("name", ""),
        "aliases": record.get("aliases", []),
        "sequence_available": bool(record.get("canonical_sequence")),
        "sequence_preview": (
            str(record.get("canonical_sequence", ""))[:8] + "..."
            if include_sequence and len(str(record.get("canonical_sequence", ""))) > 8
            else ""
        ),
        "length": record.get("length", 0),
        "source_organism": record.get("source_organism", ""),
        "peptide_type": record.get("peptide_type", "unknown"),
        "structure_type": record.get("structure_type", "unknown"),
        "modifications": record.get("modifications", []),
        "unusual_residues": record.get("unusual_residues", []),
        "activity_labels": record.get("activity_labels", []),
        "target_contexts": record.get("target_contexts", []),
        "source_databases": sources,
        "computed_features": {
            "length": sequence_properties.get("canonical_length") or features.get("length") or record.get("length", 0),
            "net_charge": features.get("net_charge"),
            "molecular_weight": features.get("molecular_weight"),
            "hydrophobic_fraction": features.get("hydrophobic_ratio") or features.get("hydrophobic_fraction"),
            "hydrophobic_moment": features.get("hydrophobic_moment"),
            "KR_fraction": features.get("KR_fraction"),
            "Cys_count": features.get("Cys_count"),
            "aromatic_fraction": features.get("aromatic_fraction"),
            "variant_group_id": features.get("variant_group_id"),
        },
        "sequence_properties": sequence_properties,
        "availability": record.get("_availability", {}),
        "curation_flags": _public_curation_flags(record.get("curation_flags", [])),
        "evidence_count": len(record.get("evidence_refs", []) or record.get("evidence_cards", []) or []),
    }
    if include_sequence:
        public["canonical_sequence"] = record.get("canonical_sequence", "")
        public["display_sequence"] = record.get("display_sequence", "")
    return public


class AMPDatabaseService:
    def __init__(self, repository: AMPDataRepository | None = None):
        self.repository = repository or AMPDataRepository()
        self._initialized = False

    def ensure_initialized(self) -> None:
        if self._initialized:
            return
        if self.repository.count_records() == 0:
            AMPDataIngestionService(self.repository).ingest_local_repository()
        self._initialized = True

    def status(self) -> dict[str, Any]:
        self.ensure_initialized()
        status = self.repository.status()
        status["source_count"] = len(status.get("source_counts", {}))
        status["data_quality_warnings"] = [
            "license_terms_are_source_specific",
            "assay_condition_metadata_may_be_incomplete_in_local_snapshots",
            "modified_peptides_are_linked_as_variants_not_silently_merged",
        ]
        return status

    def sources(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        counts = self.repository.source_counts()
        overrides = {
            source_id: {
                "record_count": count,
                "status": "indexed" if count else "not_ingested",
            }
            for source_id, count in counts.items()
        }
        return source_registry_dict(overrides)

    def search(self, **filters: Any) -> dict[str, Any]:
        self.ensure_initialized()
        records, total = self.repository.search(filters)
        public = [_public_record(row, include_sequence=bool(filters.get("include_sequence"))) for row in records]
        source_facets: dict[str, int] = {}
        activity_facets: dict[str, int] = {}
        target_facets: dict[str, int] = {}
        for row in public:
            for source in row.get("source_databases", []) or []:
                source_facets[str(source)] = source_facets.get(str(source), 0) + 1
            for label in row.get("activity_labels", [])[:5]:
                activity_facets[str(label)] = activity_facets.get(str(label), 0) + 1
            for target in row.get("target_contexts", [])[:5]:
                target_facets[str(target)] = target_facets.get(str(target), 0) + 1
        return {
            "records": public,
            "total": total,
            "facets": {
                "source": source_facets,
                "activity_label": activity_facets,
                "target_context": target_facets,
            },
            "query_debug": {
                "filters": {k: v for k, v in filters.items() if v not in (None, "", False)},
                "sequence_policy": "hidden_by_default",
                "storage": str(self.repository.db_path),
            },
        }

    def get_record(self, internal_id: str, *, include_sequence: bool = False) -> dict[str, Any] | None:
        self.ensure_initialized()
        record = self.repository.get_record(internal_id)
        if not record:
            return None
        public = _public_record(record, include_sequence=include_sequence)
        public.update(
            {
                "source_attribution": record.get("source_attributions", []),
                "bioactivity": record.get("bioactivities", []),
                "toxicity": record.get("toxicities", []),
                "stability": record.get("stabilities", []),
                "structure": record.get("structures", []),
                "evidence_cards": record.get("evidence_cards", []),
                "literature_refs": record.get("literature_refs", []),
                "data_quality_flags": record.get("curation_flags", []),
            }
        )
        return public

    def sequence_search(
        self,
        sequence: str,
        *,
        mode: str = "identity",
        identity_threshold: float = 0.7,
        limit: int = 10,
        include_sequence: bool = False,
    ) -> dict[str, Any]:
        self.ensure_initialized()
        seq_info = normalize_sequence(sequence)
        query = seq_info["canonical_sequence"]
        matches: list[dict[str, Any]] = []
        if not query:
            return {"query": {"valid": False, "warnings": seq_info.get("curation_flags", [])}, "matches": [], "total": 0}
        for row in self.repository.all_sequences():
            subject = row.get("canonical_sequence", "")
            identity = 1.0 if query == subject else identity_fraction(query, subject)
            exact = query == subject
            threshold = 1.0 if mode == "exact" else float(identity_threshold or 0.7)
            if mode == "exact" and not exact:
                continue
            if mode != "exact" and identity < threshold:
                continue
            match = {
                "internal_id": row.get("internal_id"),
                "name": row.get("name", ""),
                "source_databases": row.get("source_databases", []),
                "identity": round(identity, 4),
                "identity_percent": round(identity * 100.0, 2),
                "coverage_percent": round(min(len(query), len(subject)) / max(len(query), 1) * 100.0, 2),
                "exact_match": exact,
                "dedup_level": dedup_level(query, subject),
                "alignment_summary": "position-wise identity proxy; not a full BLAST alignment",
            }
            if include_sequence:
                match["canonical_sequence"] = subject
            matches.append(match)
        matches.sort(key=lambda item: (item["identity"], item["coverage_percent"]), reverse=True)
        return {
            "query": {
                "valid": True,
                "length": len(query),
                "warnings": seq_info.get("curation_flags", []),
                "mode": mode,
                "identity_threshold": identity_threshold,
            },
            "matches": matches[: max(1, min(int(limit or 10), 100))],
            "total": len(matches),
        }

    def ingest_local(self, *, dry_run: bool = False, max_records: int | None = None) -> dict[str, Any]:
        run = AMPDataIngestionService(self.repository).ingest_local_repository(dry_run=dry_run, max_records=max_records)
        self._initialized = False
        return to_plain_dict(run)


@lru_cache(maxsize=1)
def get_amp_database_service() -> AMPDatabaseService:
    from runtime.project_paths import amp_database_root
    from .explorer_catalog import ExplorerCatalog
    catalog=amp_database_root()/"explorer/catalog.sqlite"
    if catalog.exists():return ExplorerCatalog(catalog)
    if catalog.parent.exists():
        raise FileNotFoundError("The imported AMP catalog is missing. Restore the verified snapshot; legacy ingestion is not a fallback.")
    return AMPDatabaseService()
