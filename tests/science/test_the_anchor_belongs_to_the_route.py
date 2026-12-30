"""Dose arithmetic for a cream, printed for a request that named the bloodstream.

dose_feasibility takes a route and withholds the comparison on a systemic one, saying that
absorption, distribution and clearance decide what reaches the site and that none of it is
computed here. The report never passed a route, so every candidate was evaluated as topical:
loading percentages, and an anchor built on pexiganan cream -- the only topical antimicrobial
peptide to reach phase 3. A researcher who opened with 血流感染、静脉给药 was pointed at a cream.

The anchor that belongs to a systemic route is the one that did not get there. Omiganan is a
12-residue indolicidin analogue that reached the clinic topically and was not taken
systemically because of haemolysis -- the endpoint the selectivity ratio estimates. Pexiganan,
iseganan and omiganan all failed phase 3, with a narrow therapeutic window named among the
shared reasons.

No threshold is encoded. The sources that state one -- "a selectivity index above 10 indicates
utility in systemic and external applications" -- trace to a patent on imidazolium compounds,
not to peptides, and this repository cites what it asserts.
"""
from amp.bench.translation_risk import (SYSTEMIC_ANCHOR, administration_route_in_their_words,
                                        dose_feasibility)


def test_the_route_is_read_from_their_own_words():
    for said in ("血流感染，静脉给药", "后面要做菌血症模型", "we need intravenous dosing",
                 "systemic administration", "败血症"):
        assert administration_route_in_their_words(said) == "systemic", said


def test_the_ordinary_words_for_the_other_route_do_not_match():
    """外用 and 局部 are how a topical request is written, and matching them would send every
    wound dressing down the systemic branch."""
    for said in ("用于慢性伤口敷料的局部外用", "做成凝胶外用", "topical gel for a wound",
                 "surface coating on a catheter", ""):
        assert administration_route_in_their_words(said) is None, said


def test_a_systemic_route_withholds_the_loading_comparison():
    dose = dose_feasibility(4.6, 2000.0, route="systemic")
    assert dose["computable"]
    assert "comparison_withheld" in dose
    assert "pharmacokinetics" in dose["comparison_withheld"]
    assert "past_the_anchor" not in dose, "the cream anchor is not the comparison for this route"


def test_a_topical_route_still_gets_the_arithmetic():
    dose = dose_feasibility(4.6, 2000.0, route="topical", loading_percent=0.8)
    assert dose["computable"] and "comparison_withheld" not in dose


def test_the_systemic_anchor_is_a_real_peptide_and_says_what_happened():
    note = SYSTEMIC_ANCHOR["note_zh"]
    assert SYSTEMIC_ANCHOR["peptide"] == "omiganan"
    assert "溶血" in note
    assert "不是可以据以注射的安全边界" in note, "it must not read as a threshold"
    assert "模型估计" in note, "both sides of the ratio are predictions"


# --- And the section itself, not only the function it calls ---------------------------

MASS = 2823.5


def a_candidate():
    """One candidate with a measured MIC bound, the shape the section renders from."""
    return {"summary": [{"candidate_id": "C1", "average_mass_da": MASS, "mass_da": MASS,
                         "measured": [{"endpoint": "MIC", "value": 128.0, "unit": "ug/mL",
                                       "qualifier": ">"}]}],
            "candidates": [{"candidate_id": "C1", "predictions": [
                {"model_name": "mic_rf", "task": "MIC regression", "value": 16.0,
                 "metrics": {"spearman": 0.4}},
                {"model_name": "hc50_m", "task": "hemolysis HC50", "value": {"hc50_uM": 118.0},
                 "metrics": {"spearman": 0.4}}]}]}


def test_a_systemic_request_is_not_answered_with_a_cream(tmp_path):
    """Through the section, because a route that is computed and never passed changes nothing.
    The first mutation run on this file was green for exactly that."""
    from studio.reports import _translation_risk_section
    section = _translation_risk_section(a_candidate(), ["C1"], chinese=True,
                                        said="耐药菌血流感染，静脉给药，后面做小鼠感染模型")
    # pexiganan is named inside the systemic note as one of the phase-3 failures, which is
    # correct; what must not appear is the cream-loading anchor built on it.
    assert "0.8% 载量" not in section, "the cream anchor is not the comparison for this route"
    assert "omiganan" in section
    assert "药代" in section, "it says what this route needs that is not computed here"


def test_a_topical_request_still_gets_the_cream_anchor(tmp_path):
    from studio.reports import _translation_risk_section
    section = _translation_risk_section(a_candidate(), ["C1"], chinese=True,
                                        said="慢性伤口敷料的局部外用")
    assert "pexiganan" in section
    assert "omiganan" not in section


def test_saying_nothing_about_the_route_keeps_the_existing_behaviour(tmp_path):
    from studio.reports import _translation_risk_section
    section = _translation_risk_section(a_candidate(), ["C1"], chinese=True)
    assert "pexiganan" in section
