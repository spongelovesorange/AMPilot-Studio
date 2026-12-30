"""The generator's delivered length follows the length_bin token, so correct it.

Measured over 24 draws each at a fixed seed, the delivered length medians are:
very_short 6.5, short 10.5, medium 22.0, long 41.5. The old mapping read those names
as if they described the requested range, so a 12-20 request (midpoint 16) asked for
"short" and got a median of 10.5. The other attribute bins shift it further: a live
12-20 request with the researcher's charge and hydrophobicity constraints delivered
1 candidate of 16 after 208 draws -- 0.48% acceptance. No fixed table can know that,
so the bin is corrected from the lengths the generator actually returned.
"""
import pytest

from studio.candidates import _starting_length_bin, _corrected_length_bin


@pytest.mark.parametrize("window,expected", [
    ((5, 8), "very_short"),      # midpoint 6.5
    ((8, 13), "short"),          # midpoint 10.5
    ((12, 20), "short"),         # midpoint 16, nearer 10.5 than 22.0
    ((18, 26), "medium"),        # midpoint 22
    ((35, 48), "long"),          # midpoint 41.5
])
def test_the_starting_bin_comes_from_measured_medians(window, expected):
    assert _starting_length_bin(*window) == expected


def test_a_draw_that_lands_short_steps_the_bin_up():
    # Asked for 12-20, delivered single digits: the token was too small.
    assert _corrected_length_bin("short", [7, 8, 9, 9, 10, 11], 12, 20) == "medium"


def test_a_draw_that_overshoots_steps_the_bin_down():
    assert _corrected_length_bin("medium", [24, 26, 28, 30, 33], 12, 20) == "short"


def test_a_workable_draw_is_left_alone():
    """A quarter in range is enough to fill a batch; changing the token would throw
    away a working condition."""
    drawn = [7, 9, 12, 14, 16, 9, 10, 18]          # 4 of 8 inside 12-20
    assert _corrected_length_bin("short", drawn, 12, 20) == "short"


def test_the_extremes_do_not_step_past_the_ends():
    assert _corrected_length_bin("long", [44, 46, 47], 12, 20) != "long"
    assert _corrected_length_bin("very_short", [2, 3, 4], 30, 40) == "short"
    # Already at the bottom and still too long: nothing below very_short exists.
    assert _corrected_length_bin("very_short", [2, 3, 4], 1, 2) == "very_short"


def test_an_empty_draw_changes_nothing():
    assert _corrected_length_bin("short", [], 12, 20) == "short"


def test_the_correction_is_recorded_per_chunk(tmp_path, monkeypatch):
    """Each attempt keeps the bin it used and the median it delivered, so a reader
    can see the correction happen rather than guess why the batch changed."""
    from studio import candidates
    from amp.generation import generator, sanity
    from amp.tools import tc_srf_attr_generator
    from runtime.studio_store import StudioStore

    checkpoint = tmp_path / "w.pth"; checkpoint.write_bytes(b"TEST")
    script = tmp_path / "r.py"; script.write_text("# fixture")
    monkeypatch.setattr(tc_srf_attr_generator, "tc_srf_configured",
                        lambda: {"enabled": True, "checkpoint": str(checkpoint), "script": str(script)})
    monkeypatch.setattr(candidates, "runtime_root", lambda: tmp_path)
    bins, made = [], {"n": 0}

    def generate(state):
        bins.append(state["explicit_generation_constraints"]["length_bin"])
        n = state["design_space"]["num_candidates_per_route"]["tc_srf_attr_generator"]
        # Too short while the token says "short"; in range once it says "medium".
        length = 8 if bins[-1] == "short" else 15
        rows = []
        for _ in range(n):
            made["n"] += 1
            rows.append({"sequence": "ACDEFGHIKLMNPQRSTVWY"[:length - 3] + "ACDEFGHIKLMNPQRSTVWY"[made["n"] % 17:][:3],
                         "source": "fixture"})
        state["candidate_sequences"] = rows
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {"status": "ok"}}

    def filter_node(state):
        kept = [c for c in state["candidate_sequences"] if 12 <= len(c["sequence"]) <= 20]
        dropped = len(state["candidate_sequences"]) - len(kept)
        state["candidate_filter_summary"] = {"total": len(state["candidate_sequences"]), "passed": len(kept),
                                             "filtered": dropped,
                                             "flag_counts": {"length_outside_sanity_range": dropped} if dropped else {}}
        state["candidate_sequences"] = kept

    monkeypatch.setattr(generator, "candidate_generator_node", generate)
    monkeypatch.setattr(sanity, "candidate_sanity_filter_node", filter_node)
    store = StudioStore(tmp_path / "bin.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design ten, 12-20 aa.", "bin", [])
    store.start(task["id"])
    result = candidates.prepare_candidates(store, thread, task["id"], count=10, min_length=12,
                                                  max_length=20, research_context="Fixture")
    assert bins[0] == "short" and "medium" in bins, bins
    assert result["count"] == 10
    attempts = result["manifest"]["attempts"]
    assert attempts[0]["length_bin"] == "short" and attempts[0]["delivered_length_median"] == 8
    assert attempts[-1]["length_bin"] == "medium"
