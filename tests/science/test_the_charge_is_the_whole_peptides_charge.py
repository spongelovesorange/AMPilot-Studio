"""Net charge and stability, computed once and named for what they are.

Two more of the same shape as the mass and the moment: a correct computation in the
evaluation path and a second one in the dossier, and a published quantity reported on a
scale that is not its own.

Net charge decides which candidates a cationic design keeps, so a systematic offset on every
one of them is not a rounding detail.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import (whole_peptide_charge_at_ph, build_candidate_chemistry,
                                                     build_method_dependent_metrics)
from amp.analysis.deterministic_profile import build_sequence_review_profiles

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"


def dossier(sequence, **candidate):
    chemistry = build_candidate_chemistry({"candidate_id": "X", "sequence": sequence, **candidate}, sequence)
    return build_method_dependent_metrics(sequence, chemistry)


@pytest.mark.parametrize("sequence", [MELITTIN, MAGAININ2, "KWKLYKKIGCVLKCL", "DDDEEE"])
def test_the_charge_is_the_one_the_evaluation_path_records(sequence):
    """Side chains only gave melittin 4.998 -- the integer count of its basic residues --
    against 4.550 for the peptide, because the free carboxylate is a whole negative charge
    and the N-terminal ammonium is only half a positive one at pH 7.4."""
    from Bio.SeqUtils.ProtParam import ProteinAnalysis

    assert whole_peptide_charge_at_ph(sequence, 7.4) == pytest.approx(
        ProteinAnalysis(sequence).charge_at_pH(7.4), abs=1e-3)
    assert dossier(sequence)["net_charge_at_ph_7_4"]["value"] == pytest.approx(
        ProteinAnalysis(sequence).charge_at_pH(7.4), abs=1e-3)


def test_c_terminal_amidation_is_worth_a_whole_positive_charge():
    """What most natural AMPs carry, and a design decision this software's researchers make.
    It removes the carboxylate, which at pH 7.4 is fully ionised."""
    free = dossier(MELITTIN)["net_charge_at_ph_7_4"]["value"]
    amidated = dossier(MELITTIN, c_terminus="amidated")["net_charge_at_ph_7_4"]["value"]
    assert amidated - free == pytest.approx(1.0, abs=0.01)


def test_n_terminal_acetylation_removes_the_ammonium_and_only_part_of_a_charge():
    """Not symmetric with amidation: the N-terminal pKa is near 7.5, so at 7.4 the group is
    only about half protonated and capping it costs about half a charge, not one."""
    free = dossier(MELITTIN)["net_charge_at_ph_7_4"]["value"]
    acetylated = dossier(MELITTIN, n_terminus="acetylated")["net_charge_at_ph_7_4"]["value"]
    assert 0.4 < free - acetylated < 0.7


def test_the_charge_curve_and_the_headline_number_agree_at_the_same_ph():
    metrics = dossier(MELITTIN)
    headline = metrics["net_charge_at_ph_7_4"]["value"]
    assert metrics["key_charge_points"]["value"]["7.4"] == pytest.approx(headline, abs=1e-3)
    assert metrics["charge_curve"]["value"]["7.0"] > headline > metrics["charge_curve"]["value"]["8.0"], (
        "the curve and the headline are one computation, so the curve brackets it")


def test_the_instability_index_is_guruprasads():
    """A published quantity with a threshold everyone reads it against: below 40 stable,
    above 40 unstable. The composition proxy sat between 17 and 28 whatever the peptide, so
    everything read stable -- melittin at 26.9 where Guruprasad puts it at 44.7."""
    from Bio.SeqUtils.ProtParam import ProteinAnalysis

    def index(sequence):
        return build_sequence_review_profiles(sequence)["rule_computed_profile"]["instability_index"]["value"]

    assert index(MELITTIN) == pytest.approx(ProteinAnalysis(MELITTIN).instability_index(), abs=1e-4)
    assert index(MELITTIN) > 40, "melittin is above the threshold and has to read that way"
    assert index(MAGAININ2) < 40


def test_the_method_line_states_the_threshold_that_makes_the_number_readable():
    stated = build_sequence_review_profiles(MELITTIN)["rule_computed_profile"]["instability_index"]["method"]
    assert "40" in stated and "Guruprasad" in stated
    assert "not a measurement" in stated


def test_a_sequence_too_short_for_a_dipeptide_index_has_none():
    assert build_sequence_review_profiles("A")["rule_computed_profile"]["instability_index"]["value"] == 0.0
