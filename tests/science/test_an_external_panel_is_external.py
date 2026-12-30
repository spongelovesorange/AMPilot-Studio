"""A panel from someone else's laboratory is only external if it is.

`amp.measure.external` carries the APEXgo panel (Nature Machine Intelligence 8, 841-856,
2026, CC BY 4.0): 130 peptides measured against 11 strains, 854 of whose 1,430 readings are
">64 uM". Our own catalogue's wet-lab tier is 2% censored, so the measurement asking whether
a censored reading is worth keeping as a bound had almost nothing to work with. This panel is
59.7% censored, which is why it is here.

A panel is worth having only if three things hold, and all three are checked:

  * nothing in it is a near neighbour of our training data, or it is not an external test
  * every peptide has a sequence that came from the paper, not from a guess
  * the bounds stay bounds -- 854 readings arriving as a value of 64 would be the exact
    fabrication the rest of this package exists to prevent
"""
from __future__ import annotations

import json
import math

import pytest

from amp.measure import external
from amp.measure.observations import EXACT, MIC, RIGHT, load_observations
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


@pytest.fixture(scope="module")
def panel():
    rows = external.load_panel()
    if not rows:
        pytest.skip("the APEXgo panel is not installed")
    return rows


def test_the_panel_is_the_shape_the_paper_reports(panel):
    assert len(panel) == 1430
    assert len({row.sequence for row in panel}) == 130
    assert len({row.target_key for row in panel}) == 11
    censored = [row for row in panel if row.channel == RIGHT]
    assert len(censored) == 854
    assert len(panel) - len(censored) == 576


def test_every_peptide_carries_a_sequence_from_the_paper(panel):
    """130 names, 130 sequences, no duplicates and nothing inferred."""
    sequences = {row.peptide_id: row.sequence for row in panel}
    assert len(sequences) == 130
    assert len(set(sequences.values())) == 130, "two names share a sequence"
    alphabet = set("ACDEFGHIKLMNPQRSTVWY")
    for name, sequence in sequences.items():
        assert 5 <= len(sequence) <= 80, (name, sequence)
        assert not set(sequence) - alphabet, (name, sequence)


def test_a_bound_arrives_as_a_bound(panel):
    """854 readings of ">64" are not 854 readings of 64."""
    for row in panel:
        if row.channel == RIGHT:
            assert row.value_um is None, "a censored reading carries a point value"
            assert row.low_um is not None and row.high_um is None
            low, high = row.log2_bounds()
            assert high == math.inf and math.isfinite(low)
        else:
            assert row.channel == EXACT and row.value_um > 0
    assert external.truncation_ceiling(panel) == pytest.approx(math.log2(64.0))


def test_the_eleven_strains_are_one_study_and_say_so(panel):
    """Eleven tasks measured by one group. Counting them as eleven studies is the error."""
    assert len({row.study_key for row in panel}) == 1
    assert next(iter(panel)).study_key.startswith("panel:")
    organisms = {row.organism for row in panel}
    # The genus abbreviations in the paper are expanded by a declared mapping, so the target
    # encoding reaches the organism it already knows rather than falling back to its class.
    assert "Escherichia coli" in organisms and "Staphylococcus aureus" in organisms
    assert not any(organism.startswith(("E. ", "S. ", "P. ", "K. ", "A. "))
                   for organism in organisms), organisms


def test_nothing_in_it_is_a_near_neighbour_of_our_training_data(panel):
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    ours = load_observations(MIC)
    if not ours:
        pytest.skip("the AMP catalogue has no MIC readings")
    overlap = external.overlap_with(panel, ours, threshold=0.8)
    assert overlap == {}, (
        f"{len(overlap)} panel peptides have a neighbour at 80% identity in our catalogue, "
        "so a result on this panel is not an external result for them")


def test_the_panel_records_where_it_came_from_and_what_it_is_not(panel):
    notes = external.panel_notes()
    source = notes["source"]
    assert source["doi"] == "10.1038/s42256-026-01237-5"
    assert source["licence"] == "CC BY 4.0"
    assert source["citation"].startswith("Torres")
    # The checksums of both files the panel was built from, so a rebuild that produces
    # something else is visible rather than silent.
    assert len(source["mic_table_sha256"]) == 64
    assert len(source["sequence_table_sha256"]) == 64
    assert any("not eleven" in note for note in notes["what_it_is_not"])
    assert any("bound" in note for note in notes["what_it_is_not"])


def test_the_committed_panel_matches_its_own_counts():
    payload = json.loads(external.panel_path().read_text(encoding="utf-8"))
    counts = payload["counts"]
    assert counts["readings"] == len(payload["readings"])
    assert counts["peptides"] == len(payload["peptides"])
    assert counts["strains"] == len(payload["strains"])
    exact = sum(1 for row in payload["readings"] if not row["censor"])
    assert counts["exact"] == exact
    assert counts["right_censored"] == counts["readings"] - exact
