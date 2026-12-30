from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal


ClaimType = Literal[
    "activity",
    "safety",
    "stability",
    "developability",
    "novelty",
    "provenance",
    "license",
    "selection",
    "risk",
]

EvidenceStrength = Literal["direct", "indirect", "weak", "conflicting"]
EvidencePolarity = Literal["supports", "contradicts", "neutral"]


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    seq_id: str
    claim_type: ClaimType
    claim: str
    source_name: str
    source_url: str
    source_accession: str
    source_license: str
    retrieval_date: str
    evidence_strength: EvidenceStrength
    supports_or_contradicts: EvidencePolarity
    used_by_score: bool
    raw_sequence_exposed: bool = False
    context: str = ""
    organism: str = ""
    assay: str = ""
    endpoint: str = ""
    normalized_value: float | None = None
    normalized_unit: str = ""
    confidence: str = "medium"
    conflict_notes: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
