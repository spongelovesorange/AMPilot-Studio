from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


ProductionRoute = Literal["chemical_synthesis", "recombinant_expression", "cell_free_expression", "both", "undecided"]


class PartRecord(BaseModel):
    part_id: str
    name: str
    slot: str
    part_type: str
    source: str
    source_url: Optional[str] = None
    organism_context: Optional[str] = None
    length_bp: Optional[int] = None
    sequence_hash: Optional[str] = None
    sequence_available: bool = False
    sequence_available_at_source: bool = False
    sequence_status: str = "not_loaded"
    provenance_status: str = "source-reported"
    documentation_status: str = "curated metadata"
    references: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class BackboneRecord(BaseModel):
    backbone_id: str
    name: str
    source: str
    source_url: Optional[str] = None
    length_bp: Optional[int] = None
    copy_category: str
    marker_category: str
    host_context: str
    sequence_hash: Optional[str] = None
    sequence_available: bool = False
    sequence_available_at_source: bool = False
    sequence_status: str = "not_loaded"
    provenance_status: str = "source-reported"
    documentation_status: str = "curated metadata"
    references: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ConstructPreviewRequest(BaseModel):
    route: ProductionRoute = "undecided"
    selected_candidate_ids: list[str] = Field(default_factory=list)
    selected_part_ids: list[str] = Field(default_factory=list)
    backbone_id: Optional[str] = None
    formulation_context: Optional[str] = None
    include_raw_sequence: bool = False


class ConstructReviewRequest(ConstructPreviewRequest):
    run_id: Optional[str] = None
    active_candidate_id: Optional[str] = None
    review_stage: str = "route"
    route_decision: dict = Field(default_factory=dict)
    formulation_decision: dict = Field(default_factory=dict)
    preview_summary: dict = Field(default_factory=dict)
    external_review_consent: dict = Field(default_factory=dict)
