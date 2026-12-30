from __future__ import annotations

import unittest
from amp.data_quality.coverage_matrix import build_formulation_coverage_matrix, compact_matrix
from amp.data_quality.validators import validate_formulation_evidence_card
from amp.formulation.literature_expander import expanded_card_from_paper
from amp.formulation.schemas import FormulationEvidenceCard
from amp.formulation.search_service import FormulationSearchService


class FormulationSearchServiceTestCase(unittest.TestCase):
    def test_fixture_based_search_no_network(self) -> None:
        cards = [
            FormulationEvidenceCard(
                evidence_id="ev-hydrogel",
                claim="Hydrogel delivery can change release interpretation for antimicrobial peptides.",
                source_type="user_note",
                formulation_type="hydrogel",
                evidence_level="heuristic",
                limitation="fixture only",
                use_in_decision="review release and matrix compatibility",
                url_or_ref="fixture://hydrogel",
            ),
            FormulationEvidenceCard(
                evidence_id="ev-coating",
                claim="Surface coating contexts require adsorption and retained-activity review.",
                source_type="user_note",
                formulation_type="coating",
                evidence_level="heuristic",
                limitation="fixture only",
                use_in_decision="review material surface caveats",
                url_or_ref="fixture://coating",
            ),
        ]
        service = FormulationSearchService(evidence_cards=cards)
        results = service.search("AMP hydrogel release stability")
        self.assertTrue(results)
        self.assertEqual(results[0].evidence_id, "ev-hydrogel")

    def test_query_builder_includes_formulation_context_terms(self) -> None:
        service = FormulationSearchService.with_seed_evidence()
        queries = service.build_queries("wound dressing hydrogel formulation")
        self.assertTrue(any("hydrogel" in query for query in queries))
        self.assertTrue(any("wound" in query for query in queries))


def test_expanded_card_extracts_non_operational_formulation_fields():
    card = expanded_card_from_paper(
        {
            "source_name": "PubMed",
            "title": "LL-37 hydrogel delivery for antimicrobial wound dressing review",
            "abstract": (
                "This review discusses antimicrobial peptide LL-37 in hydrogel wound dressing "
                "delivery systems, reported antimicrobial activity, release behavior, and "
                "cytotoxicity context."
            ),
            "pmid": "12345",
            "journal": "Fixture Journal",
            "year": "2025",
            "url": "https://pubmed.ncbi.nlm.nih.gov/12345/",
            "license": "metadata_only",
            "retrieved_at": "2026-06-23T00:00:00Z",
            "provenance": "fixture",
        },
        "antimicrobial peptide hydrogel reported antimicrobial activity",
    )
    assert card is not None
    payload = card.as_dict()
    assert payload["formulation_type"] == "hydrogel"
    assert "hydrogel" in payload["carrier_or_matrix_terms"]
    assert "release_profile" in payload["concern_tags"]
    assert "reported_activity" in payload["effect_tags"]
    assert "LL-37" in payload["amp_or_candidate_refs"]
    assert not validate_formulation_evidence_card(payload)


def test_expanded_card_redacts_parameter_like_snippet_text():
    card = expanded_card_from_paper(
        {
            "source_name": "Europe PMC",
            "title": "Antimicrobial peptide nanoparticle formulation metadata",
            "abstract": (
                "Antimicrobial peptide nanoparticle carrier systems reported antimicrobial "
                "activity at 10 ug/ml after 24 hours and release context."
            ),
            "doi": "10.0000/fixture",
            "url": "https://doi.org/10.0000/fixture",
            "license": "metadata_only",
            "retrieved_at": "2026-06-23T00:00:00Z",
            "provenance": "fixture",
        },
        "antimicrobial peptide nanoparticle reported antimicrobial activity",
    )
    assert card is not None
    snippet = card.as_dict()["evidence_snippet"]
    assert "10 ug/ml" not in snippet.lower()
    assert "24 hours" not in snippet.lower()
    assert not validate_formulation_evidence_card(card.as_dict())


def test_formulation_coverage_matrix_counts_seeded_cells():
    matrix = build_formulation_coverage_matrix(
        [
            {
                "evidence_id": "e1",
                "formulation_type": "hydrogel",
                "claim": "Hydrogel matrices can affect release and matrix binding interpretation.",
                "source_name": "fixture",
                "evidence_level": "review",
                "retrieved_at": "2026-01-01T00:00:00Z",
            }
        ]
    )
    compact = compact_matrix(matrix)
    assert compact["hydrogel"]["release_profile"] == "seeded"
    assert matrix.summary["non_empty_cells"] >= 1
