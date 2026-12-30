"""The isoelectric point, which nothing exercised until it was four pH units wrong.

`estimate_isoelectric_point` was `5.5 + charge / length * 2.4`. charge/length cannot exceed
1, so the function's structural maximum was 7.9 and every cationic peptide -- the whole class
this software designs -- was reported as near-neutral. No test called the function, so the
error lived in a number the interface labelled "calculated". These are the checks that fail
on that formula, written so that no pI implementation can quietly return the wrong half of
the scale again.
"""
from __future__ import annotations

import pytest
from Bio.SeqUtils.ProtParam import ProteinAnalysis

from amp.tools.sequence_utils import estimate_charge, estimate_isoelectric_point

# The three candidates a first-time user was offered for drug-resistant A. baumannii.
CATIONIC = ("GGVKLNIPPLKKKK", "KFKRRLEIGKKFKK", "GLAKTTASWLASK")


@pytest.mark.parametrize("sequence", CATIONIC)
def test_a_cationic_peptide_is_reported_as_basic(sequence):
    """The failure a newcomer acts on: "6.36" reads as neutral at physiological pH."""
    assert estimate_charge(sequence) > 0
    assert estimate_isoelectric_point(sequence) > 9.0


def test_the_old_ceiling_is_gone():
    """Poly-lysine is the most cationic peptide there is; the surrogate capped it at 7.9."""
    assert estimate_isoelectric_point("K" * 14) == pytest.approx(11.11, abs=0.05)
    assert estimate_isoelectric_point("R" * 10) > 11.0


def test_an_acidic_peptide_is_reported_as_acidic():
    assert estimate_isoelectric_point("DDEEDDEE") < 4.5


def test_the_value_matches_the_model_the_evaluation_path_already_used():
    """Two pI paths coexisted and disagreed; this pins them to the same model."""
    for sequence in CATIONIC:
        assert estimate_isoelectric_point(sequence) == pytest.approx(
            ProteinAnalysis(sequence).isoelectric_point(), abs=0.01)


def test_pI_moves_with_charge_across_the_neutral_line():
    acidic = estimate_isoelectric_point("GGVKLNIPPLDDDD")
    basic = estimate_isoelectric_point("GGVKLNIPPLKKKK")
    assert acidic < 7.0 < basic


def test_an_empty_sequence_does_not_raise():
    assert estimate_isoelectric_point("") == 0.0
    assert estimate_isoelectric_point("---") == 0.0
