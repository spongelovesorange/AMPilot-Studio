"""The route, drawn from state rather than left to how the answer happens to word it.

The agent compared both routes, computed the right one, and had the reasoning in hand from
the tool. What it told the researcher was "这批的路线已经定为 chemical_synthesis" -- the raw
enum, stated as settled, with no reason given. Someone who does not know there were two
routes reads that as a setting they were never shown, which is exactly what happened: the
owner asked afterwards whether it had been a default.
"""
from __future__ import annotations

import pytest

from amp.bench.synthesis_order import synthesis_order
from studio.milestones import BUILDERS, production_route


def test_the_card_is_built_from_the_order_form_result():
    card = production_route(synthesis_order(candidate_count=3, length=13, cysteines=0).as_dict())
    assert card["kind"] == "production_route"
    assert card["route"] == "chemical_synthesis"
    assert card["produces_a_plasmid"] is False


def test_the_card_never_shows_the_raw_enum_to_a_reader():
    card = production_route(synthesis_order(length=13, cysteines=0).as_dict())
    assert card["label_zh"] == "化学合成"
    assert card["label_en"] == "Chemical synthesis"
    assert "chemical_synthesis" not in card["why_zh"]
    assert "chemical_synthesis" not in card["label_zh"]


def test_the_card_carries_the_reason_not_just_the_verdict():
    card = production_route(synthesis_order(length=13, cysteines=0).as_dict())
    assert "13" in card["why_zh"]
    assert "没有质粒" in card["why_zh"]
    assert "no plasmid" in card["why_en"]


def test_an_expression_route_says_it_does_produce_a_plasmid():
    card = production_route(synthesis_order(length=170, cysteines=0).as_dict())
    assert card["route"] == "recombinant_expression"
    assert card["produces_a_plasmid"] is True
    assert card["label_zh"] == "重组表达"


def test_the_builder_is_registered_for_the_tool():
    result = synthesis_order(length=13, cysteines=0).as_dict()
    assert BUILDERS["synthesis_order_form"](result) == production_route(result)


def test_a_result_with_no_route_builds_no_card():
    assert production_route({}) is None
    assert production_route({"route": {}}) is None
