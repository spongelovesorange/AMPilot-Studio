"""A length window the generator cannot draw, accepted and then silently unmet.

prepare_candidates validates max_length up to 80, and the bundled checkpoint's own length sampler
tops out at 48. A request for 55-60 residues was accepted, drew for three minutes across six
chunks, had every sequence filtered on length, and came back with "the configured local generator
ran but nothing it drew passed the basic checks" -- which names no ceiling. Three runs of the same
60-residue design died there, and the third one, holding no candidates but asked for a plasmid,
invented a candidate ID to carry on. The guards caught the invented ID; nothing caught the cause.
"""
import pathlib, sys
import pytest


def run(tmp_path, monkeypatch, *, min_length, max_length, ceiling, drawn_length):
    from studio import candidates
    from amp.tools import tc_srf_attr_generator
    from amp.generation import generator, sanity
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "长链抗菌肽，重组表达。", "req-aaaaaaa", [])
    store.start(task["id"])
    checkpoint = tmp_path / "trained.pth"; checkpoint.write_bytes(b"TEST WEIGHTS")
    script = tmp_path / "runner.py"; script.write_text("# fixture")
    monkeypatch.setattr(tc_srf_attr_generator, "tc_srf_configured",
                        lambda: {"enabled": True, "checkpoint": str(checkpoint), "script": str(script)})
    monkeypatch.setattr(candidates, "runtime_root", lambda: tmp_path)
    chunks = []

    def generate(state):
        chunks.append(1)
        # What the checkpoint actually draws, which is why the filter rejects everything.
        state["candidate_sequences"] = [{"sequence": "K" * drawn_length, "source": "fixture"}]
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {
            "status": "ok", "length_sampling": {"max_len": ceiling}}}
    monkeypatch.setattr(generator, "candidate_generator_node", generate)
    monkeypatch.setattr(sanity, "candidate_sanity_filter_node",
                        lambda state: state.update(candidate_sequences=[
                            c for c in state["candidate_sequences"]
                            if min_length <= len(c["sequence"]) <= max_length]))
    result = candidates.prepare_candidates(store, thread, task["id"], count=8,
                                                  min_length=min_length, max_length=max_length,
                                                  research_context="Fixture")
    return result, len(chunks)


def test_a_window_above_the_ceiling_stops_after_one_chunk_and_names_it(tmp_path, monkeypatch):
    result, chunks = run(tmp_path, monkeypatch, min_length=55, max_length=60,
                         ceiling=48, drawn_length=40)
    assert result["status"] == "no_candidates"
    assert chunks == 1, "one chunk is enough to know the ceiling; it drew " + str(chunks)
    assert "48" in result["reason"] and "55-60" in result["reason"]
    # It must not read as a constraint to relax, because no window inside the request exists.
    assert "capability limit" in result["reason"]


def test_a_window_inside_the_ceiling_is_not_cut_short(tmp_path, monkeypatch):
    """An ordinary shortfall keeps drawing and keeps its own explanation."""
    result, chunks = run(tmp_path, monkeypatch, min_length=12, max_length=24,
                         ceiling=48, drawn_length=40)
    assert chunks > 1
    assert "capability limit" not in str(result.get("reason") or "")


def test_a_generator_that_reports_no_ceiling_is_left_alone(tmp_path, monkeypatch):
    """Absent the diagnostic there is nothing to compare against, so behaviour is unchanged."""
    result, chunks = run(tmp_path, monkeypatch, min_length=55, max_length=60,
                         ceiling=None, drawn_length=40)
    assert chunks > 1
    assert "capability limit" not in str(result.get("reason") or "")
