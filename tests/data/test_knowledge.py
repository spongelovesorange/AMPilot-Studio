from __future__ import annotations

import json
import os
import tempfile
import unittest
from amp.ingestion.build_knowledge_corpus import build_amp_knowledge_corpus, chunk_documents
from amp.literature.knowledge_corpus import (
    REQUIRED_EVIDENCE_FIELDS,
    load_amp_corpus_system_prompt_seed,
    search_amp_corpus,
)
from pathlib import Path
from unittest.mock import patch


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


class AMPKnowledgeCorpusTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self._tmp.name)
        self._env = patch.dict(os.environ, {"AEGIS_RUNTIME_ROOT": str(self.runtime)})
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()

    def test_chunk_documents_keeps_provenance_and_flags_operational_text(self) -> None:
        chunks = chunk_documents(
            [
                {
                    "source_id": "fixture",
                    "source_type": "wikipedia",
                    "source_name": "Wikipedia",
                    "title": "Antimicrobial peptides",
                    "source_url": "https://example.test/wiki",
                    "license": "CC BY-SA 4.0",
                    "retrieved_at": "2026-01-01T00:00:00Z",
                    "provenance": "fixture",
                    "text": "Antimicrobial peptides are components of innate immune systems.",
                    "tags": ["fixture"],
                    "safe_for_system_prompt": True,
                },
                {
                    "source_id": "unsafe",
                    "source_type": "formulation_evidence",
                    "source_name": "Fixture",
                    "title": "Unsafe",
                    "source_url": "https://example.test/form",
                    "license": "metadata_only",
                    "retrieved_at": "2026-01-01T00:00:00Z",
                    "provenance": "fixture",
                    "text": "Use exact ratio and exact time.",
                    "safe_for_system_prompt": False,
                },
            ],
            chunk_chars=200,
        )

        self.assertEqual(chunks[0]["source_name"], "Wikipedia")
        self.assertTrue(chunks[0]["safe_for_system_prompt"])
        self.assertTrue(chunks[0]["rag_eligible"])
        self.assertFalse(chunks[1]["rag_eligible"])
        self.assertTrue(chunks[1]["safety_flags"]["sop_like"])

    def test_build_local_corpus_outputs_manifest_and_jsonl(self) -> None:
        _write_jsonl(
            self.runtime / "knowledge" / "literature_records.jsonl",
            [
                {
                    "literature_id": "lit-1",
                    "title": "Antimicrobial peptide review",
                    "abstract": "A review of antimicrobial peptide biology.",
                    "source_attributions": [
                        {
                            "source_name": "PubMed",
                            "source_url": "https://pubmed.ncbi.nlm.nih.gov/1/",
                            "license": "metadata_only",
                            "retrieved_at": "2026-01-01T00:00:00Z",
                            "provenance": "fixture",
                        }
                    ],
                }
            ],
        )
        _write_jsonl(
            self.runtime / "knowledge" / "claim_cards.jsonl",
            [
                {
                    "claim_id": "claim-1",
                    "claim_text": "Literature metadata provides AMP curation context.",
                    "source_name": "PubMed",
                    "source_url": "https://pubmed.ncbi.nlm.nih.gov/1/",
                    "citation": "Fixture citation",
                    "limitations": ["Context only"],
                }
            ],
        )
        formulation = self.runtime / "formulation" / "formulation_evidence.json"
        formulation.parent.mkdir(parents=True, exist_ok=True)
        formulation.write_text(
            json.dumps(
                [
                    {
                        "evidence_id": "form-1",
                        "claim": "Hydrogel matrices can affect release interpretation.",
                        "source_name": "Fixture",
                        "source_url": "https://example.test/form",
                        "license": "metadata_only",
                        "retrieved_at": "2026-01-01T00:00:00Z",
                        "provenance": "fixture",
                        "limitation": "Context only",
                        "use_in_decision": "Review release caveat.",
                    }
                ]
            ),
            encoding="utf-8",
        )

        manifest = build_amp_knowledge_corpus(include_web=False, include_local=True)

        self.assertEqual(manifest["document_count"], 3)
        self.assertEqual(manifest["chunk_count"], 3)
        self.assertTrue((self.runtime / "knowledge" / "amp_corpus" / "chunks.jsonl").exists())
        self.assertIn("local_literature", manifest["source_breakdown"])
        first_chunk = json.loads((self.runtime / "knowledge" / "amp_corpus" / "chunks.jsonl").read_text().splitlines()[0])
        self.assertIn("source_url", first_chunk)
        self.assertIn("provenance", first_chunk)


class AMPCorpusRetrieverTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime = Path(self._tmp.name)
        self._env = patch.dict(os.environ, {"AEGIS_RUNTIME_ROOT": str(self.runtime)})
        self._env.start()
        corpus = self.runtime / "knowledge" / "amp_corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        (corpus / "manifest.json").write_text(
            json.dumps(
                {
                    "schema": "ampilot_amp_knowledge_corpus_v1",
                    "document_count": 3,
                    "chunk_count": 3,
                    "rag_eligible_chunk_count": 2,
                    "safe_for_system_prompt_chunk_count": 1,
                }
            ),
            encoding="utf-8",
        )
        (corpus / "system_prompt_seed.md").write_text("Use corpus chunks as retrieval context only.", encoding="utf-8")
        self.rows = [
            {
                "chunk_id": "kc:good",
                "source_id": "wiki-amp",
                "source_type": "wikipedia",
                "source_name": "Wikipedia",
                "source_url": "https://example.test/amp",
                "license": "CC BY-SA 4.0",
                "retrieved_at": "2026-01-01T00:00:00Z",
                "provenance": "fixture",
                "title": "Antimicrobial peptides",
                "text": "Antimicrobial peptides are host-defense molecules discussed in innate immunity.",
                "tags": ["amp", "background"],
                "priority": 0.9,
                "rag_eligible": True,
                "safe_for_system_prompt": True,
                "safety_flags": {"sop_like": False, "sequence_edit_strategy": False},
                "text_sha256": "abc",
            },
            {
                "chunk_id": "kc:unsafe",
                "source_id": "form-unsafe",
                "source_type": "formulation_evidence",
                "source_name": "Fixture",
                "source_url": "https://example.test/form",
                "license": "metadata_only",
                "retrieved_at": "2026-01-01T00:00:00Z",
                "provenance": "fixture",
                "title": "Unsafe formulation details",
                "text": "Hydrogel exact ratio and exact time details.",
                "tags": ["hydrogel"],
                "priority": 1.0,
                "rag_eligible": True,
                "safe_for_system_prompt": False,
                "safety_flags": {"sop_like": True, "sequence_edit_strategy": False},
                "text_sha256": "def",
            },
            {
                "chunk_id": "kc:not-rag",
                "source_id": "claim-hidden",
                "source_type": "claim_card",
                "source_name": "Fixture",
                "source_url": "https://example.test/claim",
                "license": "metadata_only",
                "retrieved_at": "2026-01-01T00:00:00Z",
                "provenance": "fixture",
                "title": "Hydrogel claim",
                "text": "Hydrogel context should not be used because this row is not RAG eligible.",
                "tags": ["hydrogel"],
                "priority": 1.0,
                "rag_eligible": False,
                "safe_for_system_prompt": False,
                "safety_flags": {"sop_like": False, "sequence_edit_strategy": False},
                "text_sha256": "ghi",
            },
        ]
        _write_jsonl(corpus / "chunks.jsonl", self.rows)

    def tearDown(self) -> None:
        self._env.stop()
        self._tmp.cleanup()

    def test_search_returns_only_safe_rag_eligible_chunks_with_provenance(self) -> None:
        result = search_amp_corpus("What is an antimicrobial peptide?", limit=5)

        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["hit_count"], 1)
        hit = result["hits"][0]
        self.assertEqual(hit["chunk_id"], "kc:good")
        for field in REQUIRED_EVIDENCE_FIELDS:
            self.assertTrue(hit[field])
        self.assertEqual(hit["retrieval_policy"], result["retrieval_policy"])

    def test_search_filters_sop_like_and_non_rag_rows(self) -> None:
        result = search_amp_corpus("hydrogel exact ratio", limit=5)

        ids = {row["chunk_id"] for row in result["hits"]}
        self.assertNotIn("kc:unsafe", ids)
        self.assertNotIn("kc:not-rag", ids)
        self.assertGreaterEqual(result["skipped"]["safety_flagged"], 1)
        self.assertGreaterEqual(result["skipped"]["not_rag_eligible"], 1)

    def test_system_prompt_seed_loads_short_policy_text(self) -> None:
        seed = load_amp_corpus_system_prompt_seed()

        self.assertIn("retrieval context", seed)
