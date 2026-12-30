"""The beta hydrophobic moment was the alpha moment multiplied by 0.65.

`hydrophobic_moment_beta_proxy` shipped `estimate_hydrophobic_moment(seq) * 0.65` while the
real quantity -- Eisenberg's moment evaluated at the 180-degree strand spacing -- was already
implemented a module away and used for the alpha angle. Measured over nine reference peptides
the true beta/alpha ratio runs from 0.000 to 0.830, so a single constant was wrong by up to
0.195 in both directions.

Two consequences made it more than imprecise:

  * A constant multiple cannot reorder anything, so the "beta" moment could only ever repeat
    the alpha moment's ranking. The real one does not: at 180 degrees melittin sits above
    magainin-2, and the scaled number put magainin-2 above melittin.
  * Sequences with no amphipathic periodicity at all have a beta moment of exactly zero.
    Poly-lysine, poly-alanine and an alternating repeat were all given a nonzero one -- the
    same defect as calling poly-lysine an amphipathic helix, which was fixed for the alpha
    angle and missed here.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import (
    build_candidate_chemistry,
    build_method_dependent_metrics,
)
from amp.tools.sequence_utils import (
    ALPHA_HELIX_ANGLE,
    BETA_STRAND_ANGLE,
    MOMENT_WINDOW,
    _eisenberg_scale,
    hydrophobic_moment,
    normalize_sequence,
)

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"


def moments(sequence):
    seq = normalize_sequence(sequence)
    metrics = build_method_dependent_metrics(seq, build_candidate_chemistry({"sequence": seq}, seq))
    return (metrics["hydrophobic_moment_alpha_proxy"]["value"],
            metrics["hydrophobic_moment_beta"]["value"])


def test_the_beta_moment_is_the_moment_at_180_degrees():
    """Computed, not scaled: it must equal the implementation it claims to use."""
    for sequence in (MELITTIN, MAGAININ2):
        _, beta = moments(sequence)
        assert beta == pytest.approx(hydrophobic_moment(sequence, BETA_STRAND_ANGLE), abs=5e-5)


def test_the_beta_moment_is_not_a_fixed_multiple_of_the_alpha_moment():
    """The shape of the defect, independent of which constant was chosen.

    If beta were any constant times alpha, the ratio would be identical for both peptides.
    """
    ratios = []
    for sequence in (MELITTIN, MAGAININ2):
        alpha, beta = moments(sequence)
        assert alpha > 0
        ratios.append(beta / alpha)
    assert abs(ratios[0] - ratios[1]) > 0.1, (
        f"beta/alpha is near-constant across peptides ({ratios}), which is what a scaling does")


def test_the_beta_moment_reorders_peptides_the_alpha_moment_cannot():
    """The consequence: a second angle is only worth reporting if it can say something new."""
    melittin_alpha, melittin_beta = moments(MELITTIN)
    magainin_alpha, magainin_beta = moments(MAGAININ2)
    assert magainin_alpha > melittin_alpha, "alpha order changed; this test needs rewriting"
    assert melittin_beta > magainin_beta, (
        "the beta moment repeats the alpha ordering, so it is carrying no information")


@pytest.mark.parametrize("sequence", ["KKKKKKKKKK", "AAAAAAAAAA", "VKLFPVKLFP"])
def test_a_scaling_invents_amphipathicity_where_the_real_moment_is_zero(sequence):
    """0.65 times a nonzero alpha moment is nonzero, which gave these three amphipathicity.

    All three are ten residues long, and that is load-bearing -- see the parity test below.
    The first version of this test was named for "no strand periodicity" and asserted a flat
    zero, which is not a property of homopolymers at all: it is a property of an even-length
    window. The test passed on the parity of the lengths it happened to pick.
    """
    alpha, beta = moments(sequence)
    assert len(sequence) % 2 == 0 and len(sequence) < MOMENT_WINDOW
    assert beta == 0.0, f"{sequence} should cancel exactly at 180 degrees but reports {beta}"
    assert alpha * 0.65 > 0.0, (
        "this sequence no longer exposes the defect; pick one whose alpha moment is nonzero")


def test_the_beta_moment_of_a_homopolymer_is_a_parity_question_not_a_zero():
    """What the 180-degree moment actually does, derived and then checked against the code.

    At 180 degrees the direction alternates with each residue, so a constant scale value sums
    to zero over an even-length window and to one residue's worth over an odd-length one. The
    window is `MOMENT_WINDOW` = 11, which is odd, so a long homopolymer is NOT zero: poly-K
    settles at |h_K| / 11.
    """
    scale = _eisenberg_scale()
    expected_long = round(abs(scale["K"]) / MOMENT_WINDOW, 6)
    assert MOMENT_WINDOW % 2 == 1, "the parity rule below depends on an odd window"

    for length in range(6, 16):
        window = min(length, MOMENT_WINDOW)
        predicted = 0.0 if window % 2 == 0 else round(abs(scale["K"]) / window, 6)
        assert hydrophobic_moment("K" * length, BETA_STRAND_ANGLE) == pytest.approx(
            predicted, abs=5e-5), f"poly-K at length {length}"

    assert hydrophobic_moment("K" * 11, BETA_STRAND_ANGLE) == pytest.approx(expected_long, abs=5e-5)
    assert hydrophobic_moment("K" * 20, BETA_STRAND_ANGLE) == pytest.approx(expected_long, abs=5e-5)
    assert expected_long > 0.1, (
        "a long homopolymer has a clearly nonzero beta moment; any claim that homopolymers "
        "are zero at 180 degrees is wrong above the window length")


def test_both_moments_say_eisenberg_and_their_angle():
    """The method text is built from MOMENT_METHOD, so it cannot drift from the computation."""
    seq = normalize_sequence(MAGAININ2)
    metrics = build_method_dependent_metrics(seq, build_candidate_chemistry({"sequence": seq}, seq))
    alpha = metrics["hydrophobic_moment_alpha_proxy"]
    beta = metrics["hydrophobic_moment_beta"]
    for metric, angle in ((alpha, ALPHA_HELIX_ANGLE), (beta, BETA_STRAND_ANGLE)):
        assert "Eisenberg" in metric["method"]
        assert f"{angle:g} degree" in metric["method"]
        assert "proxy" not in metric["method"].lower(), (
            "Eisenberg's moment is a published method and must not be described as a proxy")
