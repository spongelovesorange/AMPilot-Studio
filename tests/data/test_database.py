from __future__ import annotations

import tempfile
import unittest
import os
from unittest.mock import patch
from amp.datahub.ingestion_service import AMPDataIngestionService
from amp.datahub.normalization import normalize_sequence
from amp.datahub.repository import AMPDataRepository
from amp.datahub.schemas import (
    AMPRecord,
    BioactivityRecord,
    SourceAttribution,
    StabilityRecord,
    ToxicityRecord,
)
from amp.datahub.search_service import AMPDatabaseService
from fastapi.testclient import TestClient
from pathlib import Path
from server import app


class AMPDataHubSchemaTests(unittest.TestCase):
    def test_amp_record_and_attributions(self):
        record = AMPRecord(
            internal_id="SEQ_001",
            canonical_sequence="ACD",
            sequence_hash="hash",
            source_links=[
                SourceAttribution(source_id="apd", source_record_id="A"),
                SourceAttribution(source_id="dramp", source_record_id="D"),
            ],
        )
        self.assertEqual(record.internal_id, "SEQ_001")
        self.assertEqual(len(record.source_links), 2)

    def test_assay_context_models_preserve_metadata(self):
        bio = BioactivityRecord(
            bioactivity_id="BIO_SEQ_001",
            amp_internal_id="SEQ_001",
            endpoint="MIC",
            target_organism="metadata target",
            assay_type="reported assay",
            condition_summary="source condition summary",
        )
        tox = ToxicityRecord(
            toxicity_id="TOX_SEQ_001",
            amp_internal_id="SEQ_001",
            endpoint="hemolysis",
            condition_summary="source condition summary",
        )
        stability = StabilityRecord(
            stability_id="STAB_SEQ_001",
            amp_internal_id="SEQ_001",
            endpoint="serum_stability",
            condition_summary="source condition summary",
        )
        self.assertEqual(bio.condition_summary, "source condition summary")
        self.assertEqual(tox.endpoint, "hemolysis")
        self.assertEqual(stability.endpoint, "serum_stability")

    def test_modified_sequence_is_not_silently_merged(self):
        info = normalize_sequence("A C D*")
        self.assertIn("modified_or_annotated_display_sequence", info["curation_flags"])
        self.assertEqual(info["canonical_sequence"], "ACD")
        self.assertEqual(info["display_sequence"], "A C D*")


class AMPDataHubIngestionTests(unittest.TestCase):
    def test_fixture_ingestion_normalizes_and_preserves_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = AMPDataRepository(Path(tmp) / "ampdb.sqlite")
            service = AMPDataIngestionService(repo)
            rows = [
                {
                    "source_database": "APD6",
                    "source_id": "ID_A",
                    "name": "Fixture alpha",
                    "sequence": "A C D",
                    "activity": "metadata activity",
                    "target": "metadata target",
                },
                {
                    "source_database": "DRAMP",
                    "source_id": "ID_B",
                    "name": "Fixture beta",
                    "sequence": "ACD*",
                    "toxicity": "reported metadata toxicity",
                },
            ]
            run = service.ingest_rows(rows, source_id="local_repository")
            self.assertEqual(run.records_seen, 2)
            self.assertEqual(run.records_imported, 2)
            self.assertEqual(repo.count_records(), 2)
            status = repo.status()
            self.assertEqual(status["records_with_bioactivity_data"], 1)
            self.assertEqual(status["records_with_toxicity_data"], 1)


class AMPDatabaseSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        repo = AMPDataRepository(Path(self.tmp.name) / "ampdb.sqlite")
        AMPDataIngestionService(repo).ingest_rows(
            [
                {
                    "source_database": "APD6",
                    "source_id": "ID_A",
                    "name": "Fixture alpha",
                    "sequence": "ACD",
                    "activity": "metadata activity",
                    "target": "metadata target",
                },
                {
                    "source_database": "DRAMP",
                    "source_id": "ID_B",
                    "name": "Fixture beta",
                    "sequence": "KLM",
                    "toxicity": "toxicity metadata",
                },
            ],
            source_id="local_repository",
        )
        self.service = AMPDatabaseService(repo)
        self.service._initialized = True

    def tearDown(self):
        self.tmp.cleanup()

    def test_text_search_and_facets(self):
        result = self.service.search(q="Fixture", page_size=10)
        self.assertEqual(result["total"], 2)
        self.assertIn("source", result["facets"])
        self.assertNotIn("canonical_sequence", result["records"][0])

    def test_sequence_exact_search(self):
        result = self.service.sequence_search("ACD", mode="exact")
        self.assertGreaterEqual(result["total"], 1)
        self.assertTrue(result["matches"][0]["exact_match"])


class AMPDatabaseAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A unittest class cannot take the amp_catalog fixture, and these two endpoints
        # read the catalogue. It is built locally and published nowhere, so a clone or a
        # runner has the manifests and not the file.
        from tests.conftest import AMP_CATALOG
        if not AMP_CATALOG.exists():
            raise unittest.SkipTest("the AMP catalogue is not built -- "
                                    "data/amp_database/explorer/catalog.sqlite is local-only")
        cls.mode = patch.dict(os.environ, {"AMPILOT_AUTH_MODE": "local"})
        cls.mode.start()
        cls.addClassCleanup(cls.mode.stop)
        cls.client = TestClient(app, client=("127.0.0.1", 50000), headers={"X-AMPilot-Client": "studio"})
        cls.addClassCleanup(cls.client.close)

    def test_status_and_sources(self):
        status = self.client.get("/api/ampdb/status")
        self.assertEqual(status.status_code, 200)
        self.assertIn("record_count", status.json())
        sources = self.client.get("/api/ampdb/sources")
        self.assertEqual(sources.status_code, 200)
        self.assertIn("sources", sources.json())

    def test_search_and_sequence_search(self):
        search = self.client.get("/api/ampdb/search?q=metadata&page_size=2")
        self.assertEqual(search.status_code, 200)
        self.assertIn("records", search.json())
        seq = self.client.post("/api/ampdb/sequence-search", json={"sequence": "ACD", "mode": "exact"})
        self.assertEqual(seq.status_code, 200)
        self.assertIn("matches", seq.json())
