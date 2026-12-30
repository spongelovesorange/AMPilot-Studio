"""What is published about activity at ultrashort lengths, checked against the actual batch.

The obvious guard here -- a minimum length below which the software refuses -- would have been
wrong, and reading the literature first is what caught it: a complete screen of arginine and
tryptophan sequences found measurable inhibitory activity down to four residues. So none of
these tests assert a floor. They assert the comparison the screen actually supports.
"""
import hashlib, sys, pathlib
import pytest

from amp.design.short_peptide_precedent import (batch_against_the_precedent, composition_against_the_screen,
                                              ARGININE_FRACTION_FOR_ACTIVITY, ULTRASHORT_MAX_RESIDUES)

# The eight 5-mers a live run returned for "5 aa, all Gram-negative, non-toxic, oral".
LIVE_BATCH = ["IHGNT", "SFKPE", "KRNPA", "KIPKI", "QKLAK", "GRFWR", "GGPKK", "GHRNG"]


def test_five_residues_is_not_treated_as_impossible():
    """Activity at four to five residues is documented, so a length floor would be a fabrication."""
    found = batch_against_the_precedent(["RWWRR"], gram_negative=True)
    assert found["matching_the_screen"] == 1
    assert "not_a_refusal" in found
    # The screen's own composition passes; nothing here refuses the length itself.
    assert composition_against_the_screen("RWWRR")["matches_the_screen"]


def test_the_live_batch_matched_nothing_the_screen_associated_with_activity():
    found = batch_against_the_precedent(LIVE_BATCH, gram_negative=True)
    assert found["candidates"] == 8
    assert found["matching_the_screen"] == 0
    # Five of the eight contained no arginine at all.
    assert found["without_arginine"] == 5
    assert "composition_reading" in found


def test_forty_percent_arginine_alone_is_not_the_whole_criterion():
    """GRFWR reaches the arginine fraction and still misses: its tryptophan is isolated, and the
    screen is explicit that isolated tryptophans showed no correlation with activity."""
    found = composition_against_the_screen("GRFWR")
    assert found["arginine_fraction"] == pytest.approx(ARGININE_FRACTION_FOR_ACTIVITY)
    assert found["tryptophan"] == 1 and not found["tryptophan_clustered"]
    assert found["missing"] == ["tryptophan_is_isolated"]
    assert not found["matches_the_screen"]


def test_inhibition_and_killing_are_separated_for_a_gram_negative_target():
    """No tetramer or pentamer in that screen had a detectable MBC against P. aeruginosa."""
    from amp.design.short_peptide_precedent import PUBLISHED_SCREEN
    floor = PUBLISHED_SCREEN["gram_negative_bactericidal_floor"]
    reading = batch_against_the_precedent(LIVE_BATCH, gram_negative=True)["gram_negative_reading"]
    # The prose carries the constant, so changing the floor cannot leave the sentence stale.
    assert str(floor) in reading
    # A six-residue batch is at the documented bactericidal floor, so the caveat does not apply.
    assert "gram_negative_reading" not in batch_against_the_precedent(["RWWRRR"], gram_negative=True)
    # And a Gram-positive-only target does not get the Pseudomonas caveat at all.
    assert "gram_negative_reading" not in batch_against_the_precedent(LIVE_BATCH, gram_negative=False)


def test_the_comparison_stops_above_the_ultrashort_range():
    """Past eight residues the ordinary design literature applies and this is not the question."""
    assert batch_against_the_precedent(["R" * (ULTRASHORT_MAX_RESIDUES + 1)], gram_negative=True) is None
    assert batch_against_the_precedent(["GLLKRIKTLL"], gram_negative=True) is None
    assert batch_against_the_precedent([]) is None
    assert batch_against_the_precedent(["", None]) is None


def test_it_reaches_the_saved_generation_manifest(tmp_path, monkeypatch):
    """A module that returns the right dict proves nothing about what was written down."""
    from studio import candidates
    from amp.tools import tc_srf_attr_generator
    from amp.generation import generator, sanity
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "5 aa against Acinetobacter baumannii", "request", [])
    store.start(task["id"])
    checkpoint = tmp_path / "trained.pth"; checkpoint.write_bytes(b"TEST WEIGHTS - mock")
    script = tmp_path / "runner.py"; script.write_text("# test fixture")
    monkeypatch.setattr(tc_srf_attr_generator, "tc_srf_configured",
                        lambda: {"enabled": True, "checkpoint": str(checkpoint), "script": str(script)})
    monkeypatch.setattr(candidates, "runtime_root", lambda: tmp_path)

    def generate(state):
        state["candidate_sequences"] = [{"sequence": s, "source": "fixture"} for s in LIVE_BATCH]
        state["generator_diagnostics"] = {"tc_srf_attr_generator": {"status": "ok"}}
    monkeypatch.setattr(generator, "candidate_generator_node", generate)
    monkeypatch.setattr(sanity, "candidate_sanity_filter_node", lambda state: None)
    result = candidates.prepare_candidates(store, thread, task["id"], count=8, min_length=5,
                                                  max_length=5,
                                                  research_context="Acinetobacter baumannii, gram negative")
    saved = result["manifest"]["short_peptide_precedent"]
    assert saved["matching_the_screen"] == 0 and saved["without_arginine"] == 5
    assert "gram_negative_reading" in saved
    assert "composition" in saved["published_screen"]
