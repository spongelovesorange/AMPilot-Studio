from __future__ import annotations

import json
import os
import pytest
import tempfile
import unittest
from amp.constructs.schemas import ConstructPreviewRequest
from amp.constructs.service import (
    construct_preview,
    route_options,
    search_backbones,
    search_parts,
)
from amp.ingestion.ingest_part_libraries import (
    ingest_part_libraries,
    normalize_igem_part,
    parse_addgene_search_results,
    parse_seva_records,
)
from pathlib import Path
from unittest.mock import patch


def test_route_options_are_human_decision_options():
    payload = route_options()
    routes = {item["route"] for item in payload["route_options"]}
    assert {"chemical_synthesis", "recombinant_expression", "both", "undecided"} <= routes
    text = str(payload).lower()
    assert "automatic route choice" in text
    assert "wetlab protocol" in text


def test_part_library_exposes_metadata_not_performance_claims():
    payload = search_parts(page_size=20)
    assert payload["parts"]
    first = payload["parts"][0]
    assert "documentation_readiness" in first
    text = str(payload).lower()
    assert "performance score" in text
    assert "expression yield prediction" in text
    assert "blocked" in text


def test_slot_picker_uses_public_metadata_library_when_available():
    payload = search_parts(slot="promoter", page_size=20)
    if payload["count"] <= 1:
        pytest.skip("public part metadata library is not loaded in this environment")
    assert payload["count"] > 1
    assert any(part.get("documentation_status") == "public metadata" for part in payload["parts"])
    dumped = json.dumps(payload)
    assert '"raw_sequence":' not in dumped
    assert '"sequence":' not in dumped


def test_recombinant_construct_preview_is_sequence_hidden_and_structural():
    payload = construct_preview(
        ConstructPreviewRequest(
            route="recombinant_expression",
            selected_candidate_ids=["AMP-001", "AMP-008"],
        )
    )
    assert payload["structural_validation"]["status"] == "architecture_only"
    assert payload["circular_plasmid_map"]["svg"].startswith("<svg")
    assert "no base-pair coordinates" in payload["circular_plasmid_map"]["svg"].lower()
    assert "optimized_dna" not in str(payload)
    assert "host compatibility" in str(payload["policy"]).lower()


def test_chemical_route_skips_part_library_and_construct():
    payload = construct_preview(
        ConstructPreviewRequest(
            route="chemical_synthesis",
            selected_candidate_ids=["AMP-002"],
        )
    )
    assert payload["route"] == "chemical_synthesis"
    assert payload["part_library_needed"] is False
    assert payload["construct_needed"] is False
    assert "review_sections" in payload


def test_backbone_search_has_documentation_readiness():
    payload = search_backbones(page_size=10)
    assert payload["backbones"]
    assert "documentation_readiness" in payload["backbones"][0]


class PartLibraryIngestionTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self._tmp.name)
        self._env = patch.dict(os.environ, {"AEGIS_RUNTIME_ROOT": str(self.runtime)})
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()

    def test_normalize_igem_part_discards_raw_sequence(self) -> None:
        record = normalize_igem_part(
            {
                "uuid": "u1",
                "name": "BBa_Test",
                "slug": "bba-test",
                "status": "published",
                "title": "Fixture promoter",
                "description": "Metadata only",
                "role": {"label": "Promoter", "accession": "SO:0000167"},
                "sequence": "ACGT" * 20,
                "chassis": {"designedFor": [{"id": 562, "scientificName": "Escherichia coli"}]},
            },
            retrieved_at="2026-01-01T00:00:00Z",
        )

        self.assertEqual(record["sequence_length"], 80)
        self.assertTrue(record["sequence_sha256"].startswith("sha256:"))
        self.assertFalse(record["raw_sequence_stored"])
        self.assertNotIn("sequence", record["payload"])
        self.assertIn("source_url", record)

    def test_parse_addgene_results_extracts_metadata(self) -> None:
        html = """
        <li class="list-group-item"><article><div id="Plasmids-11153" class="search-result-item">
        <h2><span><a href="/11153/">pCMV-GFP</a></span></h2>
        <span class="field-label result-item-category">Plasmid</span>
        <span class="field-label">Purpose</span></div><div class="col-sm-9 col-md-10">Expression vector</div>
        <span class="field-label">Depositor</span></div><div class="col-sm-9 col-md-10">Fixture Lab</div>
        </div></article></li>
        """
        rows = parse_addgene_search_results(html, query="promoter", retrieved_at="2026-01-01T00:00:00Z")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_library"], "Addgene")
        self.assertEqual(rows[0]["source_id"], "11153")
        self.assertEqual(rows[0]["source_url"], "https://www.addgene.org/11153/")
        self.assertFalse(rows[0]["raw_sequence_stored"])

    def test_parse_seva_records_does_not_download_sequences(self) -> None:
        rows = parse_seva_records("Download pSEVA421-Cas9-tracrRNA.gbk and pSEVA221 metadata", source_url="https://seva.test")

        self.assertGreaterEqual(len(rows), 2)
        self.assertTrue(all(not row["raw_sequence_stored"] for row in rows))
        self.assertTrue(any(row["sequence_available"] for row in rows))

    def test_local_ingest_writes_source_pages_only(self) -> None:
        with patch("amp.ingestion.ingest_part_libraries.fetch_source_pages") as mock_pages:
            mock_pages.return_value = (
                [
                    {
                        "source_name": "Fixture",
                        "source_url": "https://example.test",
                        "license": "fixture_terms",
                        "retrieved_at": "2026-01-01T00:00:00Z",
                        "provenance": "fixture",
                        "title": "Fixture source",
                        "text": "Fixture metadata",
                        "text_sha256": "sha256:test",
                    }
                ],
                [
                    {
                        "record_id": "fixture:part",
                        "source_library": "Fixture",
                        "source_id": "part",
                        "uuid": "",
                        "name": "Fixture part",
                        "slug": "fixture-part",
                        "title": "Fixture part",
                        "description": "Metadata only",
                        "part_type": "metadata",
                        "role_accession": "",
                        "status": "public",
                        "source_url": "https://example.test/part",
                        "external_source": "",
                        "sequence_available": False,
                        "sequence_length": 0,
                        "sequence_sha256": "",
                        "raw_sequence_stored": False,
                        "license": "fixture_terms",
                        "retrieved_at": "2026-01-01T00:00:00Z",
                        "provenance": "fixture",
                        "tags": ["fixture"],
                        "chassis": {},
                        "safety_flags": {},
                        "rag_eligible": True,
                        "payload": {},
                    }
                ],
                [],
            )
            manifest = ingest_part_libraries(include_igem=False, include_addgene=False, include_source_pages=True)

        self.assertEqual(manifest["sqlite_record_count"], 1)
        self.assertFalse(manifest["raw_sequence_stored"])
        records = (self.runtime / "part_libraries" / "records.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("ACGTACGT", records)
        self.assertTrue((self.runtime / "part_libraries" / "part_libraries.sqlite").exists())
