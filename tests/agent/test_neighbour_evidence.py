"""A neighbour's measured values are the strongest non-experimental evidence there is.

The dossier named a nearest catalogue entry and its identity percentage, and stopped.
The measured MIC, HC50 and therapeutic index for that same record were sitting unused
in the catalogue: 9,593 of 13,517 wet-lab entries carry a MIC with the organism it was
measured against, 1,019 carry an HC50. That is measurement rather than prediction, and
it is the one axis that answers "these are only model guesses".

It is measurement of a DIFFERENT molecule, so it gets its own evidence basis. Folding
it into `measured` would let "a neighbour was measured" be reported as "this candidate
was measured".
"""
import pytest

from studio.descriptors import (BASIS_ORDER, MEASURED, NEIGHBOUR_MEASURED, EXACT,
                                         PREDICTED, neighbour_evidence_axis)

NEIGHBOUR = {
    "name": "Ponericin-G6", "internal_id": "AMPILOT-05360", "identity_percent": 44.44,
    "measured": {"lowest_reported_mic_um": 12.0, "lowest_mic_organism": "Escherichia coli",
                 "organisms_tested": 2, "mic_records": 2, "reported_hc50_um": 85.5,
                 "reported_therapeutic_index": 7.125, "wet_lab_measured": True,
                 "basis": "dataset_reported_measurement", "limitation": "Pooled from public databases."},
}


def named(rows):
    return {row["name"]: row for row in rows}


def test_a_neighbours_measurements_reach_the_candidate():
    rows = named(neighbour_evidence_axis({"neighbors": [NEIGHBOUR]}, {}, {}))
    assert rows["neighbour_measured_mic"]["value"] == 12.0
    assert rows["neighbour_measured_hc50"]["value"] == 85.5
    assert rows["neighbour_measured_therapeutic_index"]["value"] == 7.125


def test_every_row_carries_who_it_came_from_and_how_close():
    rows = named(neighbour_evidence_axis({"neighbors": [NEIGHBOUR]}, {}, {}))
    for row in rows.values():
        assert "Ponericin-G6" in row["note"] and "44.4% identity" in row["note"]


def test_the_organism_travels_with_the_mic():
    """A MIC without its organism is not a usable number."""
    note = named(neighbour_evidence_axis({"neighbors": [NEIGHBOUR]}, {}, {}))["neighbour_measured_mic"]["note"]
    assert "Escherichia coli" in note
    assert "not evidence that this candidate shares it" in note


def test_it_is_not_recorded_as_a_measurement_of_this_candidate():
    rows = neighbour_evidence_axis({"neighbors": [NEIGHBOUR]}, {}, {})
    assert {row["basis"] for row in rows} == {NEIGHBOUR_MEASURED}
    assert NEIGHBOUR_MEASURED != MEASURED
    # Ranked below the researcher's own reading and above anything computed.
    assert BASIS_ORDER[MEASURED] < BASIS_ORDER[NEIGHBOUR_MEASURED] < BASIS_ORDER[EXACT]
    assert BASIS_ORDER[NEIGHBOUR_MEASURED] < BASIS_ORDER[PREDICTED]


def test_a_computational_catalogue_entry_is_labelled_as_one():
    neighbour = {**NEIGHBOUR, "measured": {**NEIGHBOUR["measured"], "wet_lab_measured": False}}
    note = named(neighbour_evidence_axis({"neighbors": [neighbour]}, {}, {}))["neighbour_measured_mic"]["note"]
    assert "not a wet-lab measurement" in note


def test_neighbours_without_measurements_add_nothing():
    assert neighbour_evidence_axis({"neighbors": [{"name": "X", "identity_percent": 90.0}]}, {}, {}) == []
    assert neighbour_evidence_axis({"neighbors": []}, {}, {}) == []
    assert neighbour_evidence_axis({}, {}, {}) == []


def test_only_the_closest_few_neighbours_are_carried():
    many = [{**NEIGHBOUR, "name": f"N{i}"} for i in range(8)]
    rows = neighbour_evidence_axis({"neighbors": many}, {}, {})
    assert {row["note"].split(" at ")[0] for row in rows if row["name"] != "neighbour_measured_mic_spread"} == {"N0", "N1", "N2"}


def test_the_legend_says_it_is_not_this_candidates_measurement():
    from studio.descriptors import batch_profiles
    profile = batch_profiles({"summary": [{"candidate_id": "C1"}],
                              "candidates": [{"candidate_id": "C1", "neighbors": [NEIGHBOUR], "dossier": {}}]},
                             ["C1"])
    legend = profile[0].get("basis_legend") if isinstance(profile[0], dict) and "basis_legend" in profile[0] else None
    if legend is None:                       # legend lives on the batch payload shape
        from studio.descriptors import comparison_table
        legend = comparison_table({"summary": [{"candidate_id": "C1"}],
                                   "candidates": [{"candidate_id": "C1", "neighbors": [NEIGHBOUR], "dossier": {}}]},
                                  ["C1"])["basis_legend"]
    assert "not a measurement of this candidate" in legend[NEIGHBOUR_MEASURED]


def test_three_neighbours_do_not_share_one_label():
    """Three neighbours each contribute a MIC under the same metric name.

    On a candidate card that read as `neighbour measured mic 5.3 / 10.8 / 21.4`:
    one label, three numbers, and the only thing separating them buried in a
    tooltip. Each row carries the peptide it came from as its own field.
    """
    others = [
        {**NEIGHBOUR, "name": "DeNo1057", "identity_percent": 61.5},
        {**NEIGHBOUR, "name": "AMPILOT-08234", "identity_percent": 58.3},
        {**NEIGHBOUR, "name": "Antimicrobial peptide (LLKK)3", "identity_percent": 55.0},
    ]
    rows = neighbour_evidence_axis({"neighbors": others}, {}, {})
    mics = [row for row in rows if row["name"] == "neighbour_measured_mic"]
    assert len(mics) == 3
    assert [row["subject"] for row in mics] == [
        "DeNo1057 at 61.5% identity",
        "AMPILOT-08234 at 58.3% identity",
        "Antimicrobial peptide (LLKK)3 at 55.0% identity",
    ]


def test_a_candidates_own_numbers_name_no_subject():
    """`subject` says the value is about a different molecule, so it stays empty
    on every row that is about this one."""
    from studio.descriptors import charge_axis, identity_axis
    for axis in (identity_axis, charge_axis):
        for row in axis({"sequence": "GLLKRIKTLL"}, {"length": 10}, {}):
            assert row["subject"] == ""
