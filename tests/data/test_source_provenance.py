"""Saved reading evidence survives search refreshes and further focused reads."""
import copy
import json

from runtime.source_evidence import merge_source_evidence
from runtime.studio_store import StudioStore


def paper():
    return {"id": "s_same_paper", "collection": "online_literature",
            "title": "Carrier recovery comparison", "coverage": "abstract",
            "excerpt": "Abstract: release and recovery were compared.",
            "limitation": "Only the abstract was retrieved.",
            "record": {"doi": "10.1234/example", "abstract": "An actual abstract."}}


def reading(focus, text, section="Methods"):
    source = paper()
    passage = {"section": section, "text": text, "truncated": False}
    source.update(coverage="full_text_excerpts", excerpt=f"{section}: {text}",
                  limitation="Only the returned passages were reviewed.")
    source["record"]["focused_reading"] = {
        "status": "ok", "focus": focus, "passages": [passage],
        "retrieved_at": "2026-09-11T00:00:00Z", "provenance": "Europe PMC fullTextXML",
        "limitation": "Only the returned passages were reviewed.",
    }
    return source


def raw_source(store, thread):
    with store.connect() as db:
        return json.loads(db.execute("SELECT payload FROM sources WHERE thread_id=?", (thread,)).fetchone()[0])


def test_search_refresh_keeps_thread_and_library_full_text_and_updates_metadata(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    thread = store.create_thread()["id"]
    full = reading("recovery controls", "A carrier-only control was included.")
    original = copy.deepcopy(full)
    store.save_sources(thread, [full])
    refreshed = paper()
    refreshed["title"] = "Corrected carrier recovery comparison"
    refreshed["record"]["year"] = 2025
    store.save_sources(thread, [refreshed])
    saved = raw_source(store, thread)
    assert saved["coverage"] == "full_text_excerpts"
    assert "carrier-only control" in saved["excerpt"]
    assert saved["limitation"] == full["limitation"]
    assert saved["title"] == refreshed["title"] and saved["record"]["year"] == 2025
    assert saved["record"]["focused_reading"]["passages"] == full["record"]["focused_reading"]["passages"]
    assert full == original
    library = store.search_library("carrier-only control")[0]
    assert library["coverage"] == "full_text_excerpts" and library["title"] == refreshed["title"]


def test_distinct_focuses_keep_original_passages_provenance_and_no_duplicates(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    thread = store.create_thread()["id"]
    methods = reading("controls", "A carrier-only control was included.")
    results = reading("recovery result", "Recovery varied across the materials.", "Results")
    store.save_sources(thread, [methods])
    store.save_sources(thread, [results])
    store.save_sources(thread, [results])
    saved = raw_source(store, thread)
    aggregate = saved["record"]["focused_reading"]
    assert aggregate["passages"] == [methods["record"]["focused_reading"]["passages"][0], results["record"]["focused_reading"]["passages"][0]]
    assert aggregate["focuses"] == ["controls", "recovery result"]
    assert saved["record"]["focused_readings"] == [methods["record"]["focused_reading"], results["record"]["focused_reading"]]
    assert "whole-paper" in aggregate["coverage_note"]
    assert merge_source_evidence(saved, saved) == saved


def test_search_group_metadata_preserves_all_ids_and_distinct_indexed_conditions(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    thread = store.create_thread()["id"]
    initial = reading("controls", "Source passage about controls.")
    initial["paper_group"] = {"source_ids": ["s_a"], "record_ids": ["record_a"], "record_count": 1,
                              "publication_count": 1, "studies": [{"record_id": "record_a", "assay_context": "condition A"}]}
    refresh = paper()
    refresh["paper_group"] = {"source_ids": ["s_a", "s_b"], "record_ids": ["record_a", "record_b"], "record_count": 2,
                              "publication_count": 1, "studies": [{"record_id": "record_a", "assay_context": "condition B"}, {"record_id": "record_b", "assay_context": "condition C"}]}
    store.save_sources(thread, [initial])
    store.save_sources(thread, [refresh])
    saved = raw_source(store, thread)
    group = saved["paper_group"]
    assert group["source_ids"] == ["s_a", "s_b"]
    assert group["record_ids"] == ["record_a", "record_b"] and group["record_count"] == 2
    assert len(group["studies"]) == 3 and group["publication_count"] == 1
    assert saved["coverage"] == "full_text_excerpts"


def test_empty_full_text_flag_does_not_promote_abstract_and_legacy_text_survives():
    empty = {"id": "s_same_paper", "coverage": "full_text_excerpts", "excerpt": "",
             "record": {"focused_reading": {"status": "unavailable", "passages": []}}}
    saved = merge_source_evidence(paper(), empty)
    assert saved["coverage"] == "abstract" and saved["excerpt"] == paper()["excerpt"]
    legacy = {**paper(), "coverage": "full_text_excerpts", "excerpt": "A legacy retrieved passage."}
    saved = merge_source_evidence(legacy, paper())
    assert saved["coverage"] == "full_text_excerpts" and saved["excerpt"] == legacy["excerpt"]
    assert saved["record"]["full_text_excerpt_history"][0]["excerpt"] == legacy["excerpt"]


def test_shared_library_reading_does_not_claim_it_was_read_in_another_thread(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    first, second = store.create_thread()["id"], store.create_thread()["id"]
    store.save_sources(first, [reading("controls", "Actual carrier control passage.")])
    store.save_sources(second, [paper()])
    assert raw_source(store, second)["coverage"] == "abstract"
    assert "focused_reading" not in raw_source(store, second)["record"]
    assert store.search_library("carrier control")[0]["coverage"] == "full_text_excerpts"


def test_snapshot_normalizes_old_title_only_sources_without_changing_saved_evidence(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    thread = store.create_thread()["id"]
    source = {**paper(), "excerpt": paper()["title"], "coverage": "excerpt"}
    with store.connect(True) as db:
        db.execute("INSERT INTO sources VALUES(?,?,?)", (source["id"], thread, json.dumps(source)))
    shown = store.snapshot(thread)["sources"][0]
    assert shown["coverage"] == "metadata" and shown["excerpt"] == ""
    assert raw_source(store, thread) == source


def test_artifact_task_comes_from_agent_event_and_survives_user_edit(tmp_path):
    store = StudioStore(tmp_path / "sources.sqlite")
    thread = store.create_thread()["id"]
    first, _ = store.submit(thread, "Make a document", "first", [])
    store.start(first["id"])
    artifact = store.save_artifact(thread, "Research report", "v1", author="agent", task_id=first["id"])
    store.finish(thread, first["id"])
    store.save_artifact(thread, "Research report", "User corrections", artifact_id=artifact["id"], version=1)
    assert store.snapshot(thread)["artifacts"][0]["agent_task_id"] == first["id"]
    second, _ = store.submit(thread, "Revise the document", "second", [])
    store.start(second["id"])
    store.save_artifact(thread, "Research report", "v3", artifact_id=artifact["id"], version=2, author="agent", task_id=second["id"])
    unrelated = store.save_artifact(thread, "Personal note", "User note")
    artifacts = {a["id"]: a for a in store.snapshot(thread)["artifacts"]}
    assert artifacts[artifact["id"]]["agent_task_id"] == second["id"]
    assert artifacts[unrelated["id"]]["agent_task_id"] is None
