"""A known peptide's mass is the peptide's mass, on every path that shows one.

estimate_mw is the feature the eight bundled regressors were trained on, and it carries one
extra water: every value is +18.03 Da. The candidates path knows that and substitutes the
formula-derived mass, keeping the old number beside it as legacy_mass_feature_da. The
reference-peptide path did not, so a researcher who brought in melittin -- which is what
tests/scenarios/test_known_peptide_refusal.py is about, and what every hemolysis paper uses
as its positive control -- read 2865.48 Da against a real 2847.45.

The same rule, written once and applied to one branch. This checks both.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import average_mass, monoisotopic_mass

# Free-acid linear peptides, so the published amidated forms are not the comparison. The
# catalogue's own melittin is amidated at the C terminus; the mass here is what the formula
# says for the sequence with free termini, which is what the dossier states it computes.
MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
FK13 = "FKRIVQRIKDFLR"                      # the LL-37 fragment


@pytest.mark.parametrize("sequence", [MELITTIN, FK13, "A", "AA", "KKKKKKKKKKKKKK"])
def test_the_formula_mass_agrees_with_an_independent_table(sequence):
    """Biopython's residue table is a separate implementation; they round atomic weights
    differently and agree to well under a dalton, which is what makes eighteen visible."""
    from Bio.SeqUtils import molecular_weight

    assert average_mass(sequence) == pytest.approx(
        molecular_weight(sequence, seq_type="protein"), abs=0.05)
    assert monoisotopic_mass(sequence) == pytest.approx(
        molecular_weight(sequence, seq_type="protein", monoisotopic=True), abs=0.005)


def test_there_is_one_mass_now():
    """estimate_mw carried a constant +18.03 Da, one extra water on every peptide, and stood
    because the eight regressors had learned their split thresholds against it. They are
    retrained on the corrected descriptors, so the descriptor and the formula agree."""
    from amp.tools.sequence_utils import estimate_mw

    for sequence in (MELITTIN, FK13, "A", "KKKKKKKKKKKKKK"):
        assert estimate_mw(sequence) == pytest.approx(average_mass(sequence), abs=0.05)


def test_a_reference_peptide_reports_the_peptides_mass():
    from studio.reference_peptides import profile

    reported = profile({"internal_id": "REF-1", "name": "melittin",
                        "canonical_sequence": MELITTIN})["computed"]
    assert reported["molecular_weight"] == pytest.approx(average_mass(MELITTIN), abs=0.01)
    assert reported["monoisotopic_mass"] == pytest.approx(monoisotopic_mass(MELITTIN), abs=0.01)
    assert abs(reported["molecular_weight"] - 2865.48) > 17, "the legacy feature is back"


def test_a_reference_with_no_sequence_reports_no_mass():
    from studio.reference_peptides import profile

    reported = profile({"internal_id": "REF-2", "name": "unknown"})["computed"]
    assert reported["molecular_weight"] is None
    assert reported["monoisotopic_mass"] is None
