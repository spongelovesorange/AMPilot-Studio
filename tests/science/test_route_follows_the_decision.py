"""A handoff that contained a plasmid and told the researcher there was no plasmid.

The opening message was "走大肠杆菌重组表达，不走固相合成". A His6-SUMO route was chosen, an
expression insert was designed and a GenBank saved. The generated order-form section still read
"走化学合成（固相）... 这条路线没有质粒、也没有表达构建——没有东西被构建，所以也就没有图可画",
in a document whose own 构建图 section showed the plasmid. recommended_route reads length,
cysteines and quantity, which is right when nobody has chosen and wrong once they have.
"""
import pathlib, sys

from amp.bench.synthesis_order import recommended_route, synthesis_order


def test_the_molecule_decides_only_while_nobody_has():
    """45 residues, no cysteine, milligrams: synthesis is the right default."""
    assert recommended_route(length=45, cysteines=0)["route"] == "chemical_synthesis"
    # 150 rather than 60: a 60-residue peptide is made by a convergent chemical route, and the
    # threshold that used to send it to expression only marked where routine quotes stop.
    assert recommended_route(length=150, cysteines=0)["route"] == "recombinant_expression"


def test_a_recorded_decision_outranks_the_molecule():
    found = recommended_route(length=45, cysteines=0, decided="recombinant_expression")
    assert found["route"] == "recombinant_expression"
    assert found["produces_a_plasmid"] is True
    assert found["from_a_decision"]
    # And it says so, rather than implying the molecule required it.
    assert "45" in found["why_en"]
    assert "已经选定" in found["why_zh"]


def test_the_order_form_follows_the_decision_too():
    spec = synthesis_order(candidate_count=1, length=45, cysteines=0,
                           decided_route="recombinant_expression")
    assert spec.route["route"] == "recombinant_expression"
    assert spec.route["produces_a_plasmid"] is True
    # Without the decision the same molecule still routes to synthesis.
    assert synthesis_order(candidate_count=1, length=45,
                           cysteines=0).route["route"] == "chemical_synthesis"
