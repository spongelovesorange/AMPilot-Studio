from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from runtime.event_store import EventStore
from runtime.run_store import RunStore
from runtime.event_schema import AmpEvent, ReasoningBrief, ToolTrace


class EventSchemaTests(unittest.TestCase):
    def test_amp_event_serializes_for_replay(self) -> None:
        event = AmpEvent.create(
            type="ampdb_search_started",
            run_id="RUN-EVENT-001",
            title="Searching AMP Data Hub",
            summary="Query: short cationic peptides",
            node="evidence_researcher",
            payload={"query": "short cationic peptides", "source": "amp_datahub"},
        )
        row = event.to_dict()
        dumped = json.dumps(row, ensure_ascii=False)

        self.assertEqual(row["schema_version"], "ampstudio.event.v1")
        self.assertEqual(row["run_id"], "RUN-EVENT-001")
        self.assertIn("ampdb_search_started", dumped)

    def test_tool_trace_and_reasoning_brief_are_public_summaries(self) -> None:
        trace = ToolTrace(
            run_id="RUN-TRACE-001",
            tool_name="amp_datahub.search",
            tool_type="ampdb_search",
            display_title="Searching AMP Data Hub",
            input_summary="length 8-25, positive charge, Cys 0",
        ).complete(status="success", result_summary="Found 12 local records", result_count=12)
        brief = ReasoningBrief(
            goal="Plan a non-clinical AMP candidate screen.",
            plan=["Search AMP Data Hub", "Build GenerationCondition"],
            assumptions=["Low toxicity is an objective, not generator proof."],
            uncertainty_ledger=["No wetlab MIC yet."],
            next_action="Confirm condition.",
        )

        self.assertEqual(trace.to_dict()["result_count"], 12)
        self.assertIn("hidden chain-of-thought is not exposed", brief.to_dict()["visibility_note"])

    def test_event_store_replay_filters_by_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "events.jsonl"
            store = EventStore(path)
            store.append(AmpEvent.create(type="run_created", run_id="RUN-A", title="A", status="success"))
            store.append(AmpEvent.create(type="run_created", run_id="RUN-B", title="B", status="success"))
            replay = store.replay("RUN-A")

            self.assertEqual(replay["event_count"], 1)
            self.assertEqual(replay["events"][0]["run_id"], "RUN-A")


class RunLifecycleTests(unittest.TestCase):
    def test_run_store_create_update_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "runs.json"
            store = RunStore(path)
            created = store.upsert_run("RUN-LIFE-001", mode="design", user_goal="design AMP", status="running")
            updated = store.upsert_run("RUN-LIFE-001", mode="design", active_step="ampselect_evaluator", status="completed")

            self.assertEqual(created["run_id"], "RUN-LIFE-001")
            self.assertEqual(updated["active_step"], "ampselect_evaluator")
            self.assertEqual(store.list_runs()[0]["status"], "completed")

    def test_run_store_rename_and_soft_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "runs.json"
            store = RunStore(path)
            store.upsert_run("RUN-HISTORY-001", mode="design", user_goal="design AMP", status="completed")

            renamed = store.rename_run("RUN-HISTORY-001", "Wound AMP review")
            self.assertEqual(renamed["title"], "Wound AMP review")
            self.assertEqual(store.get_run("RUN-HISTORY-001")["title"], "Wound AMP review")

            deleted = store.delete_run("RUN-HISTORY-001")
            self.assertIsNotNone(deleted.get("deleted_at"))
            self.assertIsNone(store.get_run("RUN-HISTORY-001"))
            self.assertEqual(store.list_runs(), [])
            self.assertEqual(store.count_runs(), 0)
            self.assertEqual(store.count_runs(include_deleted=True), 1)
            self.assertEqual(store.list_runs(include_deleted=True)[0]["run_id"], "RUN-HISTORY-001")
