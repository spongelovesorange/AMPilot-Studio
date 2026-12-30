"""The two descriptors with no published method still have to point the right way.

CamSol and Protein-Sol are the standards for peptide solubility and AGGRESCAN for aggregation;
none of them can run inside this deployment (web services under academic licence, or a
standalone needing a 3-D structure a 12-residue designed peptide does not have). So these two
stay local heuristics, registered as `local_solubility_heuristic` and
`local_aggregation_heuristic` and carrying no published threshold -- see
docs/measurement_provenance.md.

A heuristic is allowed arbitrary constants. It is not allowed to be monotone the wrong way,
which is what `abs(mean hydropathy)` made the solubility term: poly-N at hydropathy -3.5
scored 0.42 and poly-A at +1.8 scored 0.59, so the hydrophobic peptide read as the more
soluble of the two.
"""
import pytest

from amp.tools.sequence_utils import (estimate_aggregation_proxy, estimate_charge,
                                      estimate_solubility_proxy, mean_hydrophobicity)


def test_solubility_falls_as_the_peptide_gets_more_hydrophobic():
    """Kyte-Doolittle is signed: +4.5 is Ile, -4.5 is Arg. These four are uncharged, so the
    hydropathy term is the only one moving."""
    ladder = ["NNNNNNNNNNNN", "SSSSSSSSSSSS", "AAAAAAAAAAAA", "LLLLLLLLLLLL"]
    hydropathy = [mean_hydrophobicity(seq) for seq in ladder]
    assert hydropathy == sorted(hydropathy), "the ladder is not ordered by hydropathy"

    scores = [estimate_solubility_proxy(seq) for seq in ladder]
    assert scores == sorted(scores, reverse=True), f"not monotone in hydropathy: {scores}"
    assert scores[0] > scores[-1]


def test_the_hydrophobic_one_is_never_scored_as_the_more_soluble():
    """The exact pair that exposed the absolute value."""
    assert estimate_solubility_proxy("NNNNNNNNNNNN") > estimate_solubility_proxy("AAAAAAAAAAAA")


def test_charge_either_side_of_neutral_helps_solubility():
    """A net charge of +6 and one of -6 both keep a peptide in solution, so this term is the
    one place an absolute value belongs."""
    neutral, basic, acidic = "AAAAAAAAAAAA", "AAAKKKAAAKKK", "AAADDDAAADDD"
    assert estimate_charge(basic) > 0 > estimate_charge(acidic)
    assert estimate_solubility_proxy(basic) > estimate_solubility_proxy(neutral)
    assert estimate_solubility_proxy(acidic) > estimate_solubility_proxy(neutral)


def test_both_heuristics_stay_inside_their_declared_range():
    for seq in ("NNNNNNNNNNNN", "LLLLLLLLLLLL", "KKKKKKKKKKKK", "GIGAVLKVLTTGLPALISWIKRKRQQ",
                "C", "", "ACDEFGHIKLMNPQRSTVWY"):
        for value in (estimate_solubility_proxy(seq), estimate_aggregation_proxy(seq)):
            assert 0.0 <= value <= 1.0, f"{seq!r} left [0,1]"


def test_aggregation_rises_with_an_unbroken_aliphatic_run():
    """The only claim this one makes: a long aliphatic stretch scores above a broken one of the
    same composition. It is a rule of thumb and is registered as one."""
    unbroken, broken = "KKLLLLLLLLKK", "KLKLKLKLKLKL"
    assert estimate_aggregation_proxy(unbroken) > estimate_aggregation_proxy(broken)


def test_the_formal_charge_reproduces_the_published_records():
    """Our charge has to be comparable with the number a reviewer has already seen.

    This deployment reported only a Bjellqvist Henderson-Hasselbalch value, unlabelled:
    melittin 4.550 and magainin-2 2.585. APD gives those two peptides 6 and 3 (AP00146,
    AP00144), DRAMP gives 5 and 4, DBAASP gives magainin-2 3.00, and Mason et al. 2006 gives
    magainin-2 a nominal +4 at neutral pH. Our number matched none of them.
    """
    from amp.tools.sequence_utils import formal_charge

    melittin = "GIGAVLKVLTTGLPALISWIKRKRQQ"
    magainin2 = "GIGKFLHSAKKFGKAFVGEIMNS"

    # Melittin is naturally C-terminally amidated; APD AP00146 reports 6, which is 5 + the amide.
    assert formal_charge(melittin, c_terminal_amide=True) == 6
    assert formal_charge(melittin) == 5
    # APD AP00144 and DBAASP DBAASPR_360 both report 3 for magainin-2, His counted as 0.
    assert formal_charge(magainin2) == 3


def test_an_anionic_peptide_keeps_its_sign():
    """Anionic AMPs exist -- maximin H5 and dermcidin are the usual examples -- so the formal
    charge has to be signed. An absolute value here passes every cationic test and reports a
    net-negative peptide as positive, which is the one error that would never be noticed on
    this project's own batches."""
    from amp.tools.sequence_utils import formal_charge

    assert formal_charge("DDDEEKK") == -3
    assert formal_charge("DDDEE") == -5
    assert formal_charge("DDDEEKK", c_terminal_amide=True) == -2


def test_histidine_is_zero_and_that_is_the_convention_not_the_physics():
    """DRAMP counts His +1 and gets magainin-2 +4; DBAASP documents K/R/D/E only and gets 3.
    APD is inconsistent with itself -- 0 for magainin-2, +1 for histatin-5. We follow the
    documented DBAASP rule, so a His-rich peptide will differ from APD by design."""
    from amp.tools.sequence_utils import formal_charge

    assert formal_charge("HHHHH") == 0
    assert formal_charge("KHHHH") == 1
    assert formal_charge("KKHHDD") == 0


def test_the_two_charges_are_reported_as_two_quantities_with_their_rules():
    """They are close enough to be mistaken for each other and are not the same quantity:
    melittin is 4.550 by Henderson-Hasselbalch at pH 7.4 and 5 as a formal charge at pH 7,
    which rounds to the same integer and means something different. The rule travels with the
    number so a reader can tell which they are looking at."""
    from amp.tools.sequence_utils import FORMAL_CHARGE_RULE, estimate_charge, formal_charge

    melittin = "GIGAVLKVLTTGLPALISWIKRKRQQ"
    assert abs(estimate_charge(melittin) - formal_charge(melittin)) > 0.4
    assert "histidine counted as 0" in FORMAL_CHARGE_RULE and "pH 7" in FORMAL_CHARGE_RULE
    assert isinstance(formal_charge(melittin), int) and isinstance(estimate_charge(melittin), float)
