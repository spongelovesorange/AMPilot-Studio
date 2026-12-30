"""A requested batch size has to survive the length filter.

The requested length window is applied after generation, over the original
empirical length sampler. A real 10-candidate request drew 27 sequences, lost 25
of them to `length_outside_sanity_range` and delivered 2 -- because each chunk
asked only for the outstanding shortfall and the loop stopped after three chunks.

A later 16-candidate request for 12-20 residues delivered 4: six chunks drew 16
each and lost ~15 each to the same filter. Conditioning the sampler's length prior
on the requested window does not help -- measured at a fixed seed, the delivered
lengths are identical whether the prior is 12-20, 20-30, 30-40 or unrestricted --
so the window can only be met by drawing more, within a bounded wait, and saying
plainly why a batch came up short.
"""
import math

import pytest

from studio import candidates
from amp.generation import generator, sanity
from amp.tools import tc_srf_attr_generator
from runtime.studio_store import StudioStore

ALPHABET = "ACDEFGHIKLMNPQRSTVWY"


def workspace(tmp_path):
    store = StudioStore(tmp_path / "yield.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design ten candidates, 15-25 aa.", "yield", [])
    store.start(task["id"])
    return store, thread, task["id"]


def install(monkeypatch, tmp_path, *, accept_rate):
    """A generator whose draws mostly fall outside the requested window."""
    checkpoint = tmp_path / "trained.pth"; checkpoint.write_bytes(b"TEST WEIGHTS")
    script = tmp_path / "runner.py"; script.write_text("# fixture")
    monkeypatch.setattr(tc_srf_attr_generator, "tc_srf_configured",
                        lambda: {"enabled": True, "checkpoint": str(checkpoint), "script": str(script)})
    monkeypatch.setattr(candidates, "runtime_root", lambda: tmp_path)
    asks, made = [], {"n": 0}

    def generate(state):
        requested = state["design_space"]["num_candidates_per_route"]["tc_srf_attr_generator"]
        asks.append(requested)
        rows = []
        for _ in range(requested):
            made["n"] += 1
            index = made["n"]
            # Every `1/accept_rate`-th draw lands inside 15-25 aa; the rest are short.
            length = 18 if index % max(1, round(1 / accept_rate)) == 0 else 8
            # Distinct per draw: the loop deduplicates, so a repeating fixture
            # sequence would look like a yield failure that is not one.
            body = "".join(ALPHABET[(index // 20 ** k) % 20] for k in range(3))
            rows.append({"sequence": (body + ALPHABET[index % 20] * length)[:length],
                         "source": "fixture-trained"})
        state["candidate_sequences"] = rows
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {"status": "ok"}}

    def filter_node(state):
        kept = [c for c in state["candidate_sequences"] if 15 <= len(c["sequence"]) <= 25]
        dropped = len(state["candidate_sequences"]) - len(kept)
        state["candidate_filter_summary"] = {"total": len(state["candidate_sequences"]),
                                             "passed": len(kept), "filtered": dropped,
                                             # The real filter names each exclusion; the
                                             # shortfall report is built from these.
                                             "flag_counts": {"length_outside_sanity_range": dropped} if dropped else {}}
        state["candidate_sequences"] = kept

    monkeypatch.setattr(generator, "candidate_generator_node", generate)
    monkeypatch.setattr(sanity, "candidate_sanity_filter_node", filter_node)
    return asks


def test_a_low_acceptance_rate_still_fills_the_requested_count(tmp_path, monkeypatch):
    asks = install(monkeypatch, tmp_path, accept_rate=0.2)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10, min_length=15,
                                                  max_length=25, research_context="CRAB")
    assert result["count"] == 10
    # Later chunks draw more than the shortfall once the low rate is observed.
    assert asks[0] == 10 and max(asks[1:]) > 10


def test_the_draw_is_bounded_when_almost_nothing_passes(tmp_path, monkeypatch):
    """An impossible window must stop and report, not sample forever."""
    asks = install(monkeypatch, tmp_path, accept_rate=0.02)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10, min_length=15,
                                                  max_length=25, research_context="CRAB")
    assert len(asks) <= 10 and all(ask <= 64 for ask in asks)
    manifest = result["manifest"]
    # Whatever it delivered, the shortfall and its cause stay on the record.
    assert manifest["requested_count"] == 10
    assert manifest["returned_count"] == result["count"]
    assert manifest["filter_summary"]["filtered"] > manifest["filter_summary"]["passed"]
    # And it is explained in the researcher's terms, not left as "4 of 10".
    shortfall = manifest["shortfall"]
    assert shortfall["requested"] == 10 and shortfall["returned"] == result["count"]
    assert shortfall["main_exclusion"] == "length_outside_sanity_range"
    assert "outside the requested residue range" in shortfall["explanation"]
    assert "15-25 residues" in shortfall["explanation"]


def test_a_full_batch_carries_no_shortfall_note(tmp_path, monkeypatch):
    install(monkeypatch, tmp_path, accept_rate=1.0)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10, min_length=15,
                                                  max_length=25, research_context="CRAB")
    assert result["count"] == 10 and result["manifest"]["shortfall"] is None


def test_a_slow_low_yield_batch_stops_at_its_time_budget(tmp_path, monkeypatch):
    """Four minutes of sampling is not a batch worth waiting for unasked."""
    clock = {"t": 0.0}
    monkeypatch.setattr(candidates.time, "monotonic", lambda: clock["t"])
    monkeypatch.setenv("AMPILOT_GENERATION_SOFT_DEADLINE_SEC", "120")
    asks = install(monkeypatch, tmp_path, accept_rate=0.02)
    generate = generator.candidate_generator_node

    def slow(state):
        clock["t"] += 45.0   # Each chunk costs real time.
        generate(state)

    monkeypatch.setattr(generator, "candidate_generator_node", slow)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10, min_length=15,
                                                  max_length=25, research_context="CRAB")
    # Three chunks at 45s each puts the clock at 135s; the fourth is not started.
    assert len(asks) == 3
    assert result["manifest"]["shortfall"]["stopped_early"] == "generation_time_budget"
    assert "time budget" in result["manifest"]["shortfall"]["explanation"]


def test_a_high_acceptance_rate_does_not_oversample(tmp_path, monkeypatch):
    asks = install(monkeypatch, tmp_path, accept_rate=1.0)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10, min_length=15,
                                                  max_length=25, research_context="CRAB")
    assert result["count"] == 10
    assert asks == [10]  # One chunk, exactly what was asked for.


def test_a_generator_that_never_ran_is_not_reported_as_a_narrow_request(tmp_path, monkeypatch):
    """The two zero-yield cases need different answers.

    A live run asked for 16 peptides at 12-18 aa and got `The configured local
    generator returned no candidates passing the basic checks.` The generator had
    not run at all -- its subprocess died on an import -- so nothing was ever drawn
    and the length window was never tested. Reading that sentence, the model went
    off asking the researcher which constraint to relax, which could not have
    helped and cost a turn.
    """
    install(monkeypatch, tmp_path, accept_rate=1.0)

    def dead(state):
        state["candidate_sequences"] = []
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {
            "status": "unavailable", "reason": "external_generator_failed",
            "stderr_tail": "Traceback (most recent call last):\nModuleNotFoundError: No module named 'torch'\n"}}

    monkeypatch.setattr(generator, "candidate_generator_node", dead)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=16, min_length=12,
                                                  max_length=18, research_context="lens coating")

    assert result["status"] == "no_candidates"
    reason = result["reason"]
    assert "did not run" in reason and "external_generator_failed" in reason
    assert "relaxing them would not help" in reason
    # It stops after the first failed chunk rather than repeating a broken call.
    assert len(result["attempts"]) == 1
    # And the researcher sees the cause while it is happening, not only the model.
    progress = [event for event in store.events(thread) if event["kind"] == "research.progress"]
    assert any("TC-SRF did not run" in (event["data"].get("text") or "") for event in progress)
    assert any("No module named 'torch'" in (event["data"].get("text") or "") for event in progress)


def test_a_generator_that_ran_and_drew_nothing_usable_says_so_instead(tmp_path, monkeypatch):
    install(monkeypatch, tmp_path, accept_rate=1.0)

    def nothing_passes(state):
        state["candidate_sequences"] = []
        state["candidate_filter_summary"] = {"total": 16, "passed": 0, "filtered": 16,
                                             "flag_counts": {"length_outside_sanity_range": 16}}
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {"status": "ok"}}

    monkeypatch.setattr(generator, "candidate_generator_node", nothing_passes)
    monkeypatch.setattr(sanity, "candidate_sanity_filter_node", lambda state: None)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=16, min_length=12,
                                                  max_length=18, research_context="lens coating")
    assert result["status"] == "no_candidates"
    assert "ran but nothing it drew passed" in result["reason"]
    assert "did not run" not in result["reason"]


def test_explicit_zero_replays_multiple_chunks_and_retains_rejected_draws(tmp_path, monkeypatch):
    import hashlib
    import json
    monkeypatch.setenv("AEGIS_TC_SRF_SEED", "987")
    # The normal product time budget would stop after the first chunk.
    monkeypatch.setenv("AMPILOT_GENERATION_SOFT_DEADLINE_SEC", "-1")
    results = []
    for run in range(2):
        folder = tmp_path / str(run)
        folder.mkdir()
        install(monkeypatch, folder, accept_rate=0.2)
        store, thread, task = workspace(folder)
        result = candidates.prepare_candidates(store, thread, task, count=10,
            min_length=15, max_length=25, research_context="CRAB", seed=0)
        manifest = result["manifest"]
        attempts = manifest["attempts"]
        assert len(attempts) > 1
        assert [a["seed"] for a in attempts] == list(range(len(attempts)))
        assert manifest["seed_policy"]["source"] == "request"
        assert manifest["seed_policy"]["wall_time_limit_enabled"] is False
        raw = []
        for attempt in attempts:
            from pathlib import Path
            blob = Path(attempt["raw_artifact"]["path"]).read_bytes()
            assert hashlib.sha256(blob).hexdigest() == attempt["raw_artifact"]["sha256"]
            raw.extend(json.loads(blob)["candidates"])
        assert len(raw) > result["count"]
        assert any(len(c["sequence"]) == 8 for c in raw)
        results.append((raw, [r["sequence"] for r in store.attachment(thread, result["attachment_id"])["payload"]["rows"]]))
    assert results[0] == results[1]


def test_environment_seed_is_used_and_wraps(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_TC_SRF_SEED", "4294967295")
    install(monkeypatch, tmp_path, accept_rate=0.2)
    store, thread, task = workspace(tmp_path)
    result = candidates.prepare_candidates(store, thread, task, count=10,
        min_length=15, max_length=25, research_context="CRAB")
    assert [a["seed"] for a in result["manifest"]["attempts"]][:2] == [4294967295, 0]
    assert result["manifest"]["seed_policy"]["source"] == "environment"


@pytest.mark.parametrize("seed", [-1, 2**32, True, 0.5])
def test_invalid_seed_is_rejected_before_generation(seed):
    with pytest.raises(ValueError, match="seed"):
        candidates.prepare_candidates(None, "thread", "task", count=1,
            min_length=5, max_length=20, research_context="test", seed=seed)
