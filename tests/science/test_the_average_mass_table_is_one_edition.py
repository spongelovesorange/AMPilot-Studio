"""The average-mass element table mixed two editions of the IUPAC standard atomic weights.

Carbon read 12.011, the abridged 2021 value, beside hydrogen, nitrogen, oxygen and sulfur from
the earlier table that ExPASy ProtParam and the peptide-synthesis houses report against. One
mixed digit was the entire systematic disagreement with Biopython's independent
implementation: +0.0178 Da on a 60-carbon peptide, rising with carbon count to +0.0619 Da on
LL-37's 205.

No MS window would have missed a peptide over 0.06 Da, and the monoisotopic masses -- the ones
an MS target is actually set from -- were exact throughout. What the mismatch cost was trust: a
researcher checking our sheet against ProtParam found a disagreement in the fourth digit and
no way to tell which number was right.
"""
import pytest
from Bio.SeqUtils import molecular_weight

from amp.analysis.candidate_evidence_dossier import (
    AVG_ELEMENT_MASS,
    MONO_ELEMENT_MASS,
    average_mass,
    monoisotopic_mass,
)

# Chosen to span carbon count, which is what the defect scaled with: 100 to 205 carbons.
PEPTIDES = {
    "melittin": "GIGAVLKVLTTGLPALISWIKRKRQQ",
    "magainin_2": "GIGKFLHSAKKFGKAFVGEIMNS",
    "LL-37": "LLGDFFRKSKEKIGKEFKRIVQRIKDFLRNLVPRTES",
    "indolicidin": "ILPWKWPWWPWRR",
    "poly_K": "KKKKKKKKKK",
    "alanine": "A",
}


@pytest.mark.parametrize("name,sequence", sorted(PEPTIDES.items()))
def test_the_average_mass_agrees_with_an_independent_implementation(name, sequence):
    """Biopython sums a residue-mass table; this module sums element formulas. Two different
    routes to the same quantity have to agree, and with the mixed table they did not."""
    assert average_mass(sequence) == pytest.approx(
        molecular_weight(sequence, seq_type="protein", monoisotopic=False), abs=0.001)


@pytest.mark.parametrize("name,sequence", sorted(PEPTIDES.items()))
def test_the_monoisotopic_mass_is_exact(name, sequence):
    """These were always right, and the tolerance records how right: 1e-5 Da, not 1e-3."""
    assert monoisotopic_mass(sequence) == pytest.approx(
        molecular_weight(sequence, seq_type="protein", monoisotopic=True), abs=1e-5)


def test_the_carbon_weight_is_the_same_edition_as_the_rest_of_the_table():
    """The specific digit. 12.011 is the 2021 abridged value and the rest of this table is not
    from that edition; mixing them is what put a systematic error in every average mass."""
    assert AVG_ELEMENT_MASS["C"] == 12.0107
    assert AVG_ELEMENT_MASS["H"] == 1.00794
    assert AVG_ELEMENT_MASS["N"] == 14.0067
    assert AVG_ELEMENT_MASS["O"] == 15.9994
    assert AVG_ELEMENT_MASS["S"] == 32.065


def test_carbon_twelve_is_exactly_twelve():
    """Not a measurement: 12 is the definition of the dalton, so it carries no uncertainty."""
    assert MONO_ELEMENT_MASS["C"] == 12.0


def test_the_mixed_table_would_have_been_caught():
    """The guard is only worth having if it fails on the value that shipped.

    LL-37 carries 205 carbons, so the 0.0003 Da difference per carbon accumulates to 0.06 Da --
    sixty times the tolerance above.
    """
    mixed = {**AVG_ELEMENT_MASS, "C": 12.011}
    from amp.analysis.candidate_evidence_dossier import _mass_from_formula, _peptide_formula

    formula = _peptide_formula(PEPTIDES["LL-37"])
    drift = _mass_from_formula(formula, mixed) - _mass_from_formula(formula, AVG_ELEMENT_MASS)
    assert formula["C"] == 205
    assert drift > 0.05, f"the old table drifted by only {drift} Da; the tolerance would pass it"
