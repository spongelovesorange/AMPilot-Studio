from __future__ import annotations

import unittest
from amp.formulation.schemas import (
    CompatibilityAssessment,
    EvidenceLevel,
    ExcipientRecord,
    FormulationContext,
    FormulationEvidenceCard,
    FormulationRecord,
    FormulationType,
    RecommendationLevel,
    SourceType,
)


class FormulationSchemaTestCase(unittest.TestCase):
    def test_formulation_schemas_create_and_serialize(self) -> None:
        context = FormulationContext(
            context_id="ctx-1",
            project_id="proj-1",
            application_context="wound",
            route_or_use_context="wound dressing concept",
            desired_release="sustained",
            environment_context=["wound_fluid", "biofilm"],
            formulation_constraints=["short cationic AMP"],
            unknowns=["matrix unknown"],
            safety_notes=["non-operational review only"],
        )
        record = FormulationRecord(
            formulation_id="form-1",
            name="hydrogel review category",
            formulation_type=FormulationType.HYDROGEL,
            carrier_or_matrix="polymer matrix category",
            excipient_classes=["polymer_matrix"],
            application_contexts=["wound"],
            reported_purpose="release/stability review",
            source_refs=["manual:1"],
            evidence_level=EvidenceLevel.USER_PROVIDED,
            limitations=["not a protocol"],
        )
        excipient = ExcipientRecord(
            excipient_id="exc-1",
            name="generic polymer class",
            **{"class": "polymer"},
            role="polymer_matrix",
            compatibility_notes=["category-level compatibility review"],
            safety_notes=["official context required"],
            source_refs=["fda_iid"],
            license="official reference/manual import",
            provenance="fixture",
        )
        card = FormulationEvidenceCard(
            evidence_id="ev-1",
            claim="Hydrogel matrices may alter release and activity interpretation for AMP candidates.",
            source_type=SourceType.USER_NOTE,
            formulation_type="hydrogel",
            amp_or_candidate_refs=["ID_A"],
            evidence_level="heuristic",
            formulation_context=context,
            limitation="general category evidence only",
            use_in_decision="flag release and matrix compatibility review",
            url_or_ref="fixture://hydrogel",
        )
        assessment = CompatibilityAssessment(
            candidate_id="ID_A",
            formulation_context_id=context.context_id,
            solubility_fit="reasonable_for_review",
            evidence_refs=[card.evidence_id],
            uncertainty="medium",
            recommendation_level=RecommendationLevel.COMPATIBLE_FOR_REVIEW,
            rationale_summary="review-compatible only, not validated",
        )

        for model in [context, record, excipient, card, assessment]:
            dumped = model.as_dict()
            self.assertIsInstance(dumped, dict)
            self.assertTrue(dumped)


class FormulationEvidenceCardTestCase(unittest.TestCase):
    def test_evidence_card_requires_source_level_limitation_and_use(self) -> None:
        card = FormulationEvidenceCard(
            evidence_id="ev-1",
            claim="Coating contexts may require adsorption and release review.",
            source_type=SourceType.USER_NOTE,
            evidence_level="heuristic",
            limitation="category-level heuristic only",
            use_in_decision="flag surface/material review",
            url_or_ref="fixture://surface",
        )
        self.assertTrue(card.source_type)
        self.assertTrue(card.evidence_level)
        self.assertTrue(card.limitation)
        self.assertTrue(card.use_in_decision)

    def test_literature_evidence_requires_citation_or_reference(self) -> None:
        with self.assertRaises(ValueError):
            FormulationEvidenceCard(
                evidence_id="ev-lit-missing-source",
                claim="A paper discusses AMP hydrogel formulation.",
                source_type="literature",
                evidence_level="primary_report",
                limitation="abstract-level summary only",
                use_in_decision="inform high-level review",
            )

    def test_no_unsourced_or_overstrong_validated_claims(self) -> None:
        with self.assertRaises(ValueError):
            FormulationEvidenceCard(
                evidence_id="ev-strong",
                claim="This formulation is guaranteed to improve activity.",
                source_type="user_note",
                evidence_level="heuristic",
                limitation="not validated",
                use_in_decision="should not be accepted",
                url_or_ref="fixture://bad",
            )
