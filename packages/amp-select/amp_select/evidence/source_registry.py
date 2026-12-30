from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceInfo:
    source_name: str
    source_url: str
    source_license: str
    source_accession: str = ""


INTERNAL_PIPELINE_SOURCE = SourceInfo(
    source_name="amp_select_internal_scoring",
    source_url="local://amp_select/pipeline.py",
    source_license="project_internal",
)

USER_UPLOAD_SOURCE = SourceInfo(
    source_name="user_upload_candidate_table",
    source_url="local://input_candidate_table",
    source_license="user_provided",
)

REFERENCE_LIBRARY_SOURCE = SourceInfo(
    source_name="user_provided_reference_library",
    source_url="local://reference_library",
    source_license="user_provided_or_source_specific",
)
