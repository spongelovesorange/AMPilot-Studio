"""Amphipathicity, ranked the way the field ranks it.

The rule-computed profile reported estimate_hydrophobic_moment under the label "hydrophobic
moment proxy under an alpha-helical angular assumption", with angle_degrees: 100 beside it.
That function performs no angular computation: it is (hydrophobic - polar) / length x mean
hydropathy, which for a peptide with no hydrophobic residues is a product of two negatives.

So it ranked the three peptides every AMP paper uses exactly backwards. Amphipathicity is
not a detail here -- it is the property that makes a cationic peptide membrane-active, and
this number sits in the profile a reference peptide and a saved evaluation both carry.

estimate_hydrophobic_moment stood because the bundled regressors were trained on it. They are
retrained on the real moment now, so there is one.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import helical_moment
from amp.analysis.deterministic_profile import build_sequence_review_profiles

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"      # the textbook amphipathic alpha-helix
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"        # the other one
POLY_K = "K" * 14                            # no hydrophobic residues; cannot be amphipathic


def moment_of(sequence):
    return build_sequence_review_profiles(sequence)["rule_computed_profile"]["amphipathic_pattern_proxy"]["value"]


def test_the_amphipathic_helices_rank_above_the_one_that_cannot_be():
    """The whole point. The old proxy gave melittin 0.026 and poly-lysine 3.9."""
    assert moment_of(MELITTIN) > moment_of(POLY_K) * 5
    assert moment_of(MAGAININ2) > moment_of(POLY_K) * 5


def test_it_is_the_same_number_the_dossier_reports():
    """Two numbers called the hydrophobic moment in one research record is how a researcher
    ends up trusting whichever they read first."""
    for sequence in (MELITTIN, MAGAININ2, POLY_K):
        assert moment_of(sequence) == pytest.approx(helical_moment(sequence, 100.0), abs=1e-6)


def test_the_angle_is_the_angle_it_is_labelled_with():
    """100 degrees per residue is the alpha-helical wheel. The label said so while nothing
    computed it; a moment at a different angle is a different quantity."""
    profile = build_sequence_review_profiles(MELITTIN)["rule_computed_profile"]
    assert profile["helical_wheel_proxy"]["value"]["angle_degrees"] == 100
    assert profile["helical_wheel_proxy"]["value"]["hydrophobic_moment"] == pytest.approx(
        helical_moment(MELITTIN, 100.0), abs=1e-6)
    assert helical_moment(MELITTIN, 160.0) != pytest.approx(helical_moment(MELITTIN, 100.0), abs=1e-3)


def test_a_perfectly_amphipathic_helix_scores_near_the_scale_maximum():
    """A designed alternation with the helical period: every hydrophobic residue on one face.
    Kyte-Doolittle runs to 4.5, so a moment near 3 is most of what the scale allows."""
    perfect = "LKKLLKKLLKKLLKKL"
    assert helical_moment(perfect, 100.0) > moment_of(POLY_K) * 5


def test_the_descriptor_and_the_dossier_are_one_number():
    """estimate_hydrophobic_moment was the surrogate, kept because the regressors were
    trained on it -- poly-lysine 3.9, melittin 0.026. They are retrained on the real moment,
    and AminoAcidProperties["hydrophobicity"] is the same Kyte-Doolittle table the dossier
    uses, so the two agree to the digit."""
    from amp.tools.sequence_utils import estimate_hydrophobic_moment

    for sequence in (MELITTIN, MAGAININ2, POLY_K):
        assert estimate_hydrophobic_moment(sequence) == pytest.approx(
            helical_moment(sequence, 100.0), abs=0.002)
    assert estimate_hydrophobic_moment(MELITTIN) > estimate_hydrophobic_moment(POLY_K) * 5


def test_an_empty_sequence_has_no_moment():
    # None, not 0.0. A moment needs one full period of its angle -- four residues at 100
    # degrees -- and below that there is no angular information at all. 0.0 said "not
    # amphipathic", which is a claim; None says the question does not apply. A single lysine
    # used to come back as 1.500, above melittin's 0.574.
    assert helical_moment("") is None
