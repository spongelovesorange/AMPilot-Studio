"""What a researcher taking a construct to a synthesis company actually needs.

They said: "最后要能给我一张质粒图，我要拿去给合成公司做基因合成". What came back was a link
to an interactive picture. The sequence a synthesis company quotes on existed the whole time,
annotated, inside a 5,739 bp record that nobody named as the thing to send -- and ordering
that whole record costs orders of magnitude more than ordering the 78 bp insert.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from Bio.Seq import Seq

from amp.constructs.expression_insert_design import design_lic_fusion_insert
from studio.expression_design import _after_cleavage, _what_to_order

PEPTIDE = "FRGIFSSVVPALKKLAPSFKRILKK"
# The same His6-SUMO-TEV backbone the live thread used, from the repository's own resources
# rather than from a runtime directory that may not exist in a fresh checkout.
RESOURCES = Path(__file__).resolve().parents[2] / "backend" / "resources" / "sequence_examples"


@pytest.fixture(scope="module")
def designed():
    backbone = (RESOURCES / "1S.MacroLab.2014.gb").read_text()
    return design_lic_fusion_insert(backbone, PEPTIDE, "AMP-42a591-005", "ecoli")


def test_the_insert_sequence_itself_is_returned_not_only_its_length(designed):
    assert designed["insert_cds"]
    assert len(designed["insert_cds"]) == designed["insert_cds_bp"]


def test_the_insert_translates_back_to_the_designed_peptide(designed):
    """The one check that says this is the right molecule rather than the right length."""
    assert str(Seq(designed["insert_cds"]).translate()) == PEPTIDE + "*"


def test_the_order_block_says_order_the_insert_and_why(designed):
    block = _what_to_order({
        "insert_cds": designed["insert_cds"], "insert_cds_bp": designed["insert_cds_bp"],
        "assembled_length_bp": designed["length_bp"],
        "insert_coordinates_0based": designed["insert_coordinates_0based"],
        "codon_strategy": designed["codon_strategy"], "host_organism": designed["host_organism"],
        "restriction_sites_in_insert": designed["restriction_sites_in_insert"],
        "n_terminal_fusion_scar_after_cleavage": designed["n_terminal_fusion_scar_after_cleavage"],
        "cleavage": designed["cleavage"], "parent_peptide": PEPTIDE})
    assert block["order"] == "the insert only"
    assert block["insert_dna"] == designed["insert_cds"]
    assert block["insert_bp"] < block["assembled_plasmid_bp"]
    assert "orders of magnitude" in block["why_not_the_whole_plasmid"]
    # The one instruction that keeps the delivered DNA the same as the verified DNA.
    assert "not to re-optimise" in block["tell_the_vendor"]
    # Coordinates are 1-based where a reader will use them, against a 0-based internal record.
    assert block["insert_coordinates_1based_in_the_assembled_record"]["start"] == \
        designed["insert_coordinates_0based"]["start"] + 1


def test_restriction_sites_are_named_by_enzyme_not_dumped_as_records(designed):
    block = _what_to_order({
        "insert_cds": designed["insert_cds"], "insert_cds_bp": designed["insert_cds_bp"],
        "assembled_length_bp": designed["length_bp"],
        "insert_coordinates_0based": designed["insert_coordinates_0based"],
        "codon_strategy": designed["codon_strategy"], "host_organism": designed["host_organism"],
        "restriction_sites_in_insert": [{"enzyme": "EcoRI", "site": "GAATTC", "position_0based": 3}],
        "n_terminal_fusion_scar_after_cleavage": "", "cleavage": "", "parent_peptide": PEPTIDE})
    assert "EcoRI" in block["tell_the_vendor"]


def test_the_peptide_that_comes_off_the_column_is_not_the_designed_one():
    """TEV leaves residues behind, and every predicted number was computed without them."""
    after = _after_cleavage({"n_terminal_fusion_scar_after_cleavage": "SN",
                             "parent_peptide": PEPTIDE, "cleavage": "TEV protease (ENLYFQ)"})
    assert after["scar"] == "SN"
    assert after["mature_sequence"] == "SN" + PEPTIDE
    assert len(after["mature_sequence"]) == len(PEPTIDE) + 2
    assert "not the designed" in after["note"]
    assert "scarless protease" in after["note"]


def test_a_scarless_cleavage_says_so_plainly():
    after = _after_cleavage({"n_terminal_fusion_scar_after_cleavage": "", "parent_peptide": PEPTIDE})
    assert after["scar"] == ""
    assert "no extra residues" in after["note"]
