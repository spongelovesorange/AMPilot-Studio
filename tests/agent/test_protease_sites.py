"""Which protease matters is a property of the matrix, not of the peptide.

The candidate table had one "protease sites" column, and it silently meant trypsin:
basic residues, the serum and gut question. A researcher working in cystic fibrosis
sputum asked for elastase-susceptible sites and the table had no way to show them --
airway secretions are dominated by neutrophil elastase and proteinase 3, which cut
after small aliphatic residues, with cathepsin G cutting after bulky hydrophobics.
Counting K/R there answers a different question from the one asked.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import build_rule_based_cleavage_map


def counts(sequence):
    return build_rule_based_cleavage_map(sequence)["site_counts"]


def test_each_protease_family_is_counted_separately():
    # K, A, V, I, G, S are P1 for one family or another; F/W/L/M for a third.
    assert counts("KAVIGSFWLM") == {"basic_residue_site": 1, "small_aliphatic_site": 5,
                                    "bulky_hydrophobic_site": 3}


def test_a_lysine_rich_peptide_is_not_automatically_elastase_prone():
    """The two counts must be able to disagree, or the column adds nothing."""
    basic = counts("KAKEITKKG")
    assert basic["basic_residue_site"] == 4 and basic["small_aliphatic_site"] == 2
    hydrophobic = counts("VVWVIWGFGK")
    assert hydrophobic["basic_residue_site"] == 0 and hydrophobic["small_aliphatic_site"] == 6


def test_the_c_terminal_residue_is_not_a_cleavage_site():
    """Cleaving after the last residue releases nothing."""
    assert counts("GGGK")["basic_residue_site"] == 0
    assert counts("GGGKG")["basic_residue_site"] == 1


def test_proline_after_the_site_blocks_it():
    """Trypsin does not cut Lys-Pro or Arg-Pro, and the same holds for the other
    families here. The live batch's AMP-...-007 was reported with three basic sites;
    its C-terminal Arg is followed by proline, so two are real."""
    assert counts("GKPGG")["basic_residue_site"] == 0
    assert counts("GKAGG")["basic_residue_site"] == 1
    assert counts("CKCIPPGKIGPGQYLNRP")["basic_residue_site"] == 2


def test_a_label_never_hardcodes_one_matrix():
    """A burn-wound report carried a column headed "elastase sites (airway secretions)"
    because the label named a place instead of the protease. Neutrophils infiltrate
    more than one tissue, and which panel matters is a property of the matrix."""
    from studio.descriptors import liability_axis
    from studio.reports import _PROFILE_COLUMNS

    labels = {column[0]: (column[1], column[2]) for column in _PROFILE_COLUMNS}
    zh, en = labels["elastase_like_sites"]
    assert "\u6c14\u9053" not in zh and "airway" not in en.lower()
    assert "\u4e2d\u6027\u7c92\u7ec6\u80de" in zh and "neutrophil" in en.lower()
    note = next(row["note"] for row in liability_axis({}, {}, {"rule_based_cleavage_map": build_rule_based_cleavage_map("KAVIGSFWLMG")})
                if row["name"] == "elastase_like_sites")
    assert "wound" in note and "property of the matrix" in note


def test_the_map_says_which_matrix_each_rule_speaks_to():
    result = build_rule_based_cleavage_map("KAVIGSFWLM")
    targets = result["rule_targets"]
    assert "serum" in targets["basic_residue_site"]
    assert "elastase" in targets["small_aliphatic_site"]
    assert "cathepsin G" in targets["bulky_hydrophobic_site"]
    assert any("matrix" in limit for limit in result["limitations"])


def test_the_descriptor_profile_exposes_both_counts():
    from studio.descriptors import liability_axis
    sections = {"rule_based_cleavage_map": build_rule_based_cleavage_map("KAVIGSFWLMG")}
    named = {row["name"]: row["value"] for row in liability_axis({}, {}, sections)}
    assert named["trypsin_like_sites"] == 1
    assert named["elastase_like_sites"] == 5
    assert named["chymotrypsin_like_sites"] == 4
