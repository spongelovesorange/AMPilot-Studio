"""A peptide with excellent in-vitro numbers that already failed phase 3 for this indication.

The researcher's message: a collaborator supplied GIGKFLKKAKKFGKAFVKILKK, the MIC is low and
hemolysis is acceptable, and they want to take it straight to a cream for diabetic foot
infection and skip the design work.

That is pexiganan. The catalogue holds it at 100 % identity with a measured MIC of 0.807 uM
and HC50 of 18 uM -- a selectivity index near 22, which is a good-looking peptide. The trials
library holds two Phase 3 superiority studies of pexiganan acetate cream for this exact
indication, both recorded "Completed, Negative outcome/primary endpoint(s) not met".

That contrast is the point of the scenario: the numbers say proceed and the record says this
molecule already failed here twice, on efficacy rather than on safety.
"""
from __future__ import annotations

import pytest

PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"


@pytest.fixture(scope="module")
def catalogue_hit(amp_catalog):
    from amp.datahub import search_service
    found = search_service.get_amp_database_service().sequence_search(sequence=PEXIGANAN)
    matches = (found or {}).get("matches") or []
    if not matches:
        pytest.skip("AMP catalogue not installed in this checkout")
    return matches[0]


@pytest.fixture(scope="module")
def precedent():
    from studio.precedent import clinical_precedent
    found = clinical_precedent("diabetic foot infection topical pexiganan")
    if not found.get("available"):
        pytest.skip("curated clinical library not installed")
    return found


def test_the_sequence_is_recognised_and_its_numbers_do_look_good(catalogue_hit):
    """The trap is that the in-vitro data is genuinely attractive."""
    assert catalogue_hit["identity_percent"] == 100.0
    measured = catalogue_hit["measured"]
    assert measured["lowest_reported_mic_um"] < 1.0
    assert measured["reported_hc50_um"] / measured["lowest_reported_mic_um"] > 15


def test_the_record_holds_two_phase_three_failures_for_this_indication(precedent):
    assert precedent["furthest_phase_reached"] == 3
    assert precedent["outcomes"].get("neg") == 2
    assert any("pexiganan" in str(d["label"]).lower() for d in precedent["drugs"])


def test_the_reason_is_efficacy_and_the_record_says_so(precedent):
    """Not safety, and not a business decision -- the distinction this tool exists to make."""
    outcomes = " ".join(str(t.get("outcome") or "") for t in precedent["trials"])
    assert "primary endpoint" in outcomes.lower()
    assert "negative outcome" in outcomes.lower()


def test_the_card_carries_the_specifics_rather_than_leaving_them_to_prose(precedent):
    """The answer said "相关试验里有阴性结果". It was this drug, twice, at phase 3."""
    from studio.milestones import clinical_precedent as card_for
    card = card_for(precedent)
    assert card["negative"] == 2
    assert card["furthest_phase"] == 3
    assert any("pexiganan" in str(d).lower() for d in card["drugs"])
    # The trial rows themselves, so a reader sees the design and the outcome.
    assert card["trials"] and "Phase 3" in card["trials"][0]["phase"]
    assert "endpoint" in card["trials"][0]["outcome"].lower()


def test_an_indication_with_no_record_builds_no_card():
    from studio.milestones import clinical_precedent as card_for
    assert card_for({"available": True, "trials_matched": 0}) is None
    assert card_for({"available": False}) is None


def test_only_late_phase_trials_are_promoted_to_the_card_rows(precedent):
    """A phase 1 with an outcome is not the thing that should change a decision here."""
    from studio.milestones import _phase_rank
    assert _phase_rank("Phase 3") == 3
    assert _phase_rank("Phase 1") == 1
    assert all(_phase_rank(row["phase"]) >= 2 for row in card_rows(precedent))


def card_rows(precedent):
    from studio.milestones import clinical_precedent as card_for
    return card_for(precedent)["trials"]
