"""The last six findings from the CRKP and MRSA runs.

None of them blocked a turn, which is why they waited. Each was a thing the software knew
and either did not say, said backwards, or asked the researcher to supply instead.
"""
from __future__ import annotations

import pytest

from amp.bench.assay_conditions import already_answered_here, condition_set
from amp.bench.synthesis_order import recommended_route


@pytest.mark.parametrize("question,caught", [
    ("你们 MIC 准备用什么培养基和读数时间点？", True),
    ("MIC 用 MHB 还是 RPMI？", True),
    ("接种密度你们一般用多少？", True),
    # Genuinely theirs: the table says nothing about when to read the plate, or their capacity.
    ("读数时间点你们一般用多久？", False),
    ("你们实验室一次能做几条肽？", False),
    ("这批预算大概是多少？", False),
])
def test_a_question_the_table_already_answers_is_caught(question, caught):
    """A researcher who had written 我没做过抗菌肽 was asked which medium to use."""
    assert bool(already_answered_here(question, condition_set().conditions)) is caught


def test_the_answer_it_should_have_given_is_the_one_in_the_table():
    medium = next(c for c in condition_set().conditions if c.key == "medium")
    assert "RPMI-1640" in medium.peptide_zh
    assert "MHB" in medium.routine_zh


def test_shorter_is_not_easier_to_express():
    """A shorter length window was offered as 更利于表达. It is the other way round."""
    # 64 residues is a convergent chemical synthesis now, so it has no expression note to carry;
    # the claim this test makes is about the expression route, which 150 residues reaches.
    note = recommended_route(length=150)["length_is_not_the_expression_constraint"]
    assert "长度不是表达的瓶颈" in note
    assert "更容易被宿主蛋白酶降解" in note
    # And what actually trades against yield.
    assert "融合伙伴本身的大小" in note


def test_a_synthesis_route_does_not_carry_the_expression_note():
    assert "length_is_not_the_expression_constraint" not in recommended_route(length=14, cysteines=0)
