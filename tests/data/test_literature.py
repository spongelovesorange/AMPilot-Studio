from __future__ import annotations

import tempfile
import unittest
from amp.data_quality.literature_audit import extract_claim_cards, normalize_literature_records
from amp.literature.query_matrix import (
    formulation_literature_queries,
    resolve_literature_sources,
)
from amp.literature.repository import LiteratureRepository, build_literature_database
from amp.tools.literature_mcp import fetch_pubmed_efetch
from pathlib import Path
from unittest.mock import patch


class LiteratureDatabaseExpansionTestCase(unittest.TestCase):
    def test_query_matrix_is_broad_and_resolves_source_aliases(self) -> None:
        queries = formulation_literature_queries()
        self.assertGreaterEqual(len(queries), 30)
        self.assertTrue(any("hydrogel" in query for query in queries))
        self.assertTrue(any("nanoparticle" in query for query in queries))
        self.assertIn("openalex", resolve_literature_sources(["all"]))
        self.assertIn("biorxiv", resolve_literature_sources(["all"]))

    def test_pubmed_efetch_extracts_abstract_metadata_without_network(self) -> None:
        xml = """
        <PubmedArticleSet>
          <PubmedArticle>
            <MedlineCitation>
              <PMID>12345</PMID>
              <Article>
                <ArticleTitle>Antimicrobial peptide hydrogel formulation review</ArticleTitle>
                <Journal>
                  <Title>Fixture Journal</Title>
                  <JournalIssue><PubDate><Year>2026</Year></PubDate></JournalIssue>
                </Journal>
                <Abstract>
                  <AbstractText>Hydrogel delivery can change release and stability interpretation.</AbstractText>
                </Abstract>
              </Article>
            </MedlineCitation>
            <PubmedData>
              <ArticleIdList>
                <ArticleId IdType="doi">10.0000/test</ArticleId>
                <ArticleId IdType="pmc">PMC12345</ArticleId>
              </ArticleIdList>
            </PubmedData>
          </PubmedArticle>
        </PubmedArticleSet>
        """
        with patch("amp.tools.literature_mcp._get_text", return_value={"text": xml, "retrieved_at": "2026-01-01T00:00:00Z"}):
            papers = fetch_pubmed_efetch("12345")
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]["pmid"], "12345")
        self.assertEqual(papers[0]["doi"], "10.0000/test")
        self.assertIn("Hydrogel delivery", papers[0]["abstract"])

    def test_literature_repository_dedupes_and_searches_claim_cards(self) -> None:
        manifest = {
            "schema": "ampilot_literature_manifest_v1",
            "created_at": "2026-01-01T00:00:00Z",
            "papers": [
                {
                    "title": "Antimicrobial peptide hydrogel formulation release stability review",
                    "doi": "10.0000/hydrogel",
                    "year": "2026",
                    "abstract": "This review discusses antimicrobial peptide hydrogel formulation release and stability caveats.",
                    "source_name": "PubMed",
                    "source_url": "https://pubmed.ncbi.nlm.nih.gov/123/",
                    "license": "metadata_only",
                },
                {
                    "title": "Antimicrobial peptide hydrogel formulation release stability review",
                    "doi": "10.0000/hydrogel",
                    "year": "2026",
                    "source_name": "Crossref",
                    "source_url": "https://doi.org/10.0000/hydrogel",
                    "license": "metadata_only",
                },
            ],
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "literature.sqlite"
            status = build_literature_database(manifest, db_path=db_path)
            self.assertEqual(status["literature_record_count"], 1)
            self.assertGreaterEqual(status["claim_card_count"], 1)
            self.assertEqual(status["source_counts"]["PubMed"], 1)
            self.assertEqual(status["source_counts"]["Crossref"], 1)
            results = LiteratureRepository(db_path).search("hydrogel release", include_claims=True)
        self.assertEqual(len(results["literature_records"]), 1)
        self.assertGreaterEqual(len(results["claim_cards"]), 1)


def test_literature_dedup_and_conservative_claim_extraction():
    manifest = {
        "created_at": "2026-01-01T00:00:00Z",
        "papers": [
            {
                "title": "Antimicrobial peptide hydrogel formulation release stability review",
                "doi": "10.1/test",
                "year": "2026",
                "source_name": "PubMed",
                "source_url": "https://pubmed.ncbi.nlm.nih.gov/1/",
                "license": "metadata_only",
            },
            {
                "title": "Antimicrobial peptide hydrogel formulation release stability review",
                "doi": "10.1/test",
                "year": "2026",
                "source_name": "Crossref",
                "source_url": "https://doi.org/10.1/test",
                "license": "metadata_only",
            },
            {
                "title": "D-amino acid substitution can enhance activity",
                "pmid": "2",
                "source_name": "Europe PMC",
                "source_url": "https://europepmc.org/article/MED/2",
            },
        ],
    }
    records = normalize_literature_records(manifest)
    cards, issues = extract_claim_cards(records, manifest)
    assert len(records) == 2
    assert len(cards) == 1
    assert cards[0].limitations
    assert any("excluded from ClaimCards" in item.message for item in issues)
