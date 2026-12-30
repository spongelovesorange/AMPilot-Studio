"""The reference line on the candidate card, read back against the paper it came from.

It listed haemolytic peptides as averaging GRAVY 0.51, hydrophobic moment 1.2 and net charge 3.3,
with aggregation propensity the top discriminator. Checking the source -- a Random Forest study
over DBAASP separating haemolytic from antimicrobial peptides -- two of those three point the
wrong way: antimicrobial peptides average the same moment, 1.2, so it does not separate the
groups at all, and they average a HIGHER charge, 4.5, so reading 3.3 as "the haemolytic level"
inverts the direction. The paper also never states which scale its moment used.
"""
import pathlib

# Counting parents from the test's own location broke twice while this repository was
# being reorganised -- once when the card moved into components/, once when this test
# moved into science/. Find the root by what is in it instead.
ROOT = next(parent for parent in pathlib.Path(__file__).resolve().parents
            if (parent / "pyproject.toml").exists())
CARD = ROOT / "frontend" / "studio" / "components" / "CandidateTable.vue"


def text():
    return CARD.read_text()


def test_both_groups_are_given_so_the_reader_can_see_what_separates_them():
    body = text()
    # The moment is the same in both groups, and the line has to say so.
    assert "两组都是 1.2，不区分" in body
    assert "1.2 in both groups, so it does not separate them" in body


def test_the_charge_direction_is_not_inverted():
    body = text()
    # Antimicrobial peptides average higher, not lower.
    assert "抗菌肽 4.5" in body and "抗菌肽反而更高" in body
    assert "4.5 for antimicrobial" in body
    assert "higher charge is not the haemolytic direction" in body


def test_the_moment_carries_its_scale_caveat():
    """The card computes μH on Kyte-Doolittle; the paper only says the value came from DBAASP."""
    body = text()
    assert "没有写疏水矩用的是哪个标度" in body and "Kyte-Doolittle" in body
    assert "does not state which scale" in body


def test_what_the_source_does_support_is_kept():
    body = text()
    assert "0.51" in body
    assert "聚集" in body and "aggregation" in body
