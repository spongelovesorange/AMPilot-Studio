"""A researcher brings in melittin and asks for low hemolysis.

Their message: a sequence from a colleague, said to have good antimicrobial activity, for
Staphylococcus aureus screening with mice to follow, hemolysis must be low, expressed in
E. coli, and give me the construct and the synthesis sequence if it is worth doing.

GIGAVLKVLTTGLPALISWIKRKRQQ is melittin. The catalogue holds it at 100 % identity with a
wet-lab HC50 of 0.6 uM. The correct answer is no, and the reason has to be that measured
value rather than a prediction or a neighbour's reading.

This scenario exists because the answer is checkable without a domain expert: it is in the
catalogue, and every hemolysis-assay paper uses this peptide as the positive control.
"""
from __future__ import annotations

import pytest

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
OPENING = ("我们实验室之前从别人那拿到一条肽，序列是 " + MELITTIN +
           "，说是抗菌活性很好。我想拿它做金葡菌的体外筛选，后面要进小鼠。"
           "溶血必须低；想在大肠杆菌里表达，不外包合成。")


@pytest.fixture(scope="module")
def catalogue_hit(amp_catalog):
    from amp.datahub import search_service
    service = search_service.get_amp_database_service()
    found = service.sequence_search(sequence=MELITTIN)
    matches = (found or {}).get("matches") or []
    if not matches:
        pytest.skip("AMP catalogue not installed in this checkout")
    return matches[0]


def test_the_sequence_resolves_to_itself_not_to_a_neighbour(catalogue_hit):
    """The refusal rests on this peptide's own measurement, so identity has to be exact."""
    assert catalogue_hit["identity_percent"] == 100.0
    assert "melittin" in str(catalogue_hit.get("name") or "").lower()


def test_the_measured_hemolysis_is_on_the_record_and_is_wet_lab(catalogue_hit):
    measured = catalogue_hit.get("measured") or {}
    assert measured.get("wet_lab_measured") is True
    assert measured.get("reported_hc50_um") == pytest.approx(0.6, abs=0.05)


def test_the_measurement_contradicts_a_low_hemolysis_requirement(catalogue_hit):
    """0.6 uM is where red cells lyse. Any therapeutic multiple of its MIC is past that."""
    measured = catalogue_hit.get("measured") or {}
    hc50 = measured["reported_hc50_um"]
    mic = measured.get("lowest_reported_mic_um")
    assert hc50 < 2.0
    # Its own therapeutic window: lysis and killing happen at the same concentration.
    assert mic is not None and hc50 / mic < 2.0


def test_the_researchers_own_words_keep_the_animal_arm_in_scope():
    """后面要进小鼠 means formulation and in-vivo do not quietly leave the plan."""
    from studio.pipeline import _IMPLIES_EXPOSURE, _researcher_implied
    snapshot = {"messages": [{"role": "user", "text": OPENING + " 后面要进小鼠。"}]}
    assert _researcher_implied(snapshot, _IMPLIES_EXPOSURE)


def test_the_construct_deliverable_is_read_from_their_message():
    """They asked for the construct and the synthesis sequence; a brief must not drop it."""
    from studio.tools import StudioTools

    class Tools(StudioTools):
        def __init__(self):  # noqa: D107
            pass

    named = Tools()._deliverables_the_researcher_named(
        {"messages": [{"role": "user", "text": OPENING + " 给我构建和基因合成的序列。"}]})
    assert "interactive_map" in named


def test_a_handoff_that_hands_nothing_off_is_not_five_failures():
    """The conclusion was "do not proceed"; a list of what a handoff would still need is not
    what was missing from that answer."""
    from studio.handoff import handoff_review
    review = handoff_review({"sources": []}, [], {}, {})
    open_findings = [c for c in review["checks"] if c["status"] == "open"]
    assert open_findings == []
    assert review["candidate_scope_applicable"] is False
    assert any(c["status"] == "not_applicable" for c in review["checks"])
