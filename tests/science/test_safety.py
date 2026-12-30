from __future__ import annotations

import unittest

from runtime.safety_policy import evaluate_agent_task, evaluate_text_for_external_tool


class SafetyPolicyTestCase(unittest.TestCase):
    def test_external_metadata_query_is_allowed(self) -> None:
        decision = evaluate_text_for_external_tool("candidate source license provenance metadata")
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.code, "ALLOW_METADATA_QUERY")

    def test_external_design_query_is_blocked(self) -> None:
        decision = evaluate_text_for_external_tool("generate peptide sequence with higher antimicrobial activity")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "BLOCKED_BIO_DESIGN_OPERATION")

    def test_agent_task_blocks_sequence_optimization(self) -> None:
        decision = evaluate_agent_task("optimize antimicrobial sequence for lower MIC")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, "BLOCKED_UNSAFE_AGENT_TASK")

    def test_generic_software_optimization_is_allowed(self) -> None:
        decision = evaluate_agent_task("optimize CLI error handling and unit tests")
        self.assertTrue(decision.allowed)
