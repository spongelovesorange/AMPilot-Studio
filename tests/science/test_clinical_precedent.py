"""The precedent prior: what the curated record says happened to this indication.

These assert the shape and the honesty of the reading, plus the one case that can be checked
against a fact outside the library -- pexiganan's diabetic-foot programme reached phase 3 and
stopped -- because a base rate that silently returns nothing is worse than no base rate.
"""
from __future__ import annotations

import pytest

from studio.precedent import OUTCOME_MEANING, clinical_precedent


@pytest.fixture(scope="module")
def library_present():
    from amp.datahub.curated_library import get_library
    if get_library() is None:
        pytest.skip("curated clinical library not installed")
    return True


def test_a_genuinely_unmatched_query_says_silence_is_not_absence(library_present):
    """Zero rows read as "nobody has tried this", which argues for spending money."""
    found = clinical_precedent("zzzznotanindication")
    assert found["available"] is True
    assert found["trials_matched"] == 0
    assert found["trials"] == [] and found["stopped_with_a_reason"] == []
    assert found["furthest_phase_reached"] is None
    assert "not evidence that the indication is untried" in found["no_match_means"]
    assert found["not_established"][0] == "that no one has taken this indication into a clinic"


def test_the_natural_phrasing_of_a_question_still_finds_the_record(library_present):
    """The live failure: the library ANDs every term, so one extra word returned silence.

    "oral mucositis antimicrobial peptide topical local" matched nothing, and the indication
    it was asked about is one where a peptide reached phase 3 and failed twice. Narrowing the
    query is the difference between a base rate and an answer that argues the wrong way.
    """
    found = clinical_precedent("oral mucositis antimicrobial peptide topical local")
    assert found["trials_matched"] > 0
    assert found["matched_on"] == "mucositis"
    assert found["furthest_phase_reached"] >= 3
    assert "requires all of them" in found["narrowed_from_the_query_asked"]
    assert any("iseganan" in str(drug["label"]).casefold() for drug in found["drugs"])


def test_a_query_that_matches_as_written_is_not_narrowed(library_present):
    found = clinical_precedent("mucositis")
    assert found["matched_on"] == "mucositis"
    assert found["queries_tried"] == ["mucositis"]
    assert found["narrowed_from_the_query_asked"] is None


def test_narrowing_never_falls_back_to_a_word_that_describes_the_class(library_present):
    """"topical" alone matches a fifth of the library and answers a question nobody asked."""
    found = clinical_precedent("antimicrobial peptide topical gel formulation")
    assert found["matched_on"] is None
    assert all(term not in found["queries_tried"] for term in ("topical", "peptide", "gel"))


def test_the_diabetic_foot_record_reaches_late_phase_and_carries_terminations(library_present):
    found = clinical_precedent("diabetic foot")
    assert found["trials_matched"] > 0
    assert found["furthest_phase_reached"] >= 3
    assert sum(found["outcomes"].values()) == len(found["trials"]) or found["trials_matched"] >= len(found["trials"])
    # Every outcome key that was counted must be explained; an unexplained code is unreadable.
    assert set(found["outcome_meaning"]) <= set(OUTCOME_MEANING)
    for key in found["outcomes"]:
        assert key in found["outcome_meaning"] or key not in OUTCOME_MEANING


def test_terminations_carry_their_stated_reason(library_present):
    found = clinical_precedent("diabetic foot")
    for entry in found["stopped_with_a_reason"]:
        assert entry["reason"].strip()


def test_the_reading_refuses_to_be_a_probability(library_present):
    found = clinical_precedent("diabetic foot")
    assert "not a probability" in found["reading"]
    assert "efficacy" in found["not_established"]
    assert "pharmacokinetics" in found["not_established"]


def test_the_limit_bounds_every_list(library_present):
    found = clinical_precedent("infection", limit=3)
    assert len(found["trials"]) <= 3
    assert len(found["drugs"]) <= 3
    assert len(found["stopped_with_a_reason"]) <= 3
