"""The order form is for ordering a peptide, so it belongs to the route that orders one.

A handoff whose own heading read 走重组表达 carried twelve lines of synthesis ordering
underneath it: purity grade, net peptide content, certificate of analysis, quantity sized from
the top assay concentration. The researcher had chosen expression and had a construct designed
against it; nothing on that route is ordered from a peptide vendor. The section triggered on
the stage being reached rather than on the route the stage went down.

In the same section, the sentence explaining the route said "on length and cysteine count
alone a 45-residue peptide would be synthesised" -- to a researcher whose batch was 12 to 18
residues. The 45 was an illustration written into the string when the sentence was added, and
it printed as though it were a fact about these candidates. An example inside a generated
sentence reads as data.
"""
from amp.bench.synthesis_order import SOLID_PHASE_LENGTH_LIMIT, recommended_route, synthesis_order
from studio.reports import _synthesis_order_section


def test_the_route_explanation_uses_this_batch_s_own_length():
    said = recommended_route(length=17, cysteines=0, quantity_mg=10,
                             decided="recombinant_expression")["why_zh"]
    assert "17 个残基" in said
    assert "45" not in said, "an example length printed as a fact about these candidates"


def test_it_says_nothing_about_length_when_there_is_none_to_say():
    said = recommended_route(length=None, cysteines=None, quantity_mg=10,
                             decided="recombinant_expression")["why_zh"]
    assert "残基" not in said
    assert "已经按它设计了构建" in said


def test_a_long_peptide_keeps_the_contrast_but_with_its_own_number():
    long_enough = SOLID_PHASE_LENGTH_LIMIT + 10
    said = recommended_route(length=long_enough, cysteines=0, quantity_mg=10,
                             decided="recombinant_expression")["why_zh"]
    assert "本来会走固相合成" not in said, (
        "past the solid-phase limit it would not have been synthesised anyway")


def test_the_order_form_is_not_printed_on_the_expression_route():
    content = _synthesis_order_section(["AMP-cc9550-006"], chinese=True, length=17, cysteines=0,
                                       said="", decided_route="recombinant_expression")
    assert "走重组表达" in content, "the heading still says which route this is"
    for ordering_only in ("净肽含量", "CoA", "纯度", "表单项"):
        assert ordering_only not in content, f"{ordering_only} is synthesis ordering"
    assert "插入片段" in content, "it says where the orderable thing actually is"


def test_the_order_form_is_printed_on_the_synthesis_route():
    content = _synthesis_order_section(["AMP-cc9550-006"], chinese=True, length=17, cysteines=0,
                                       said="", decided_route="chemical_synthesis")
    assert "净肽含量" in content and "表单项" in content
    assert "走化学合成" in content


def test_an_undecided_route_still_gets_the_form_when_the_molecule_suits_it():
    """Nobody has chosen; a 17-residue cysteine-free peptide is routine solid-phase work, and
    the form is the useful thing to hand them."""
    spec = synthesis_order(candidate_count=1, length=17, cysteines=0)
    assert spec.route["route"] == "chemical_synthesis"
    content = _synthesis_order_section(["AMP-x-001"], chinese=True, length=17, cysteines=0)
    assert "表单项" in content
