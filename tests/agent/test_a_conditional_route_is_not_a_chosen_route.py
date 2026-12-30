"""A route named inside a condition is not a route the researcher chose.

Reproduced by driving the interface on 2026-12-23. The researcher, answering the brief
card, asked for "the production route with a plasmid map if recombinant" -- naming what
they wanted IF it turned out that way. The overview immediately read back

    Production route -- you chose recombinant expression; what it commits to is not
    built yet

and the synthesis tool below would have refused the other route outright, on a decision
they had not made. The card that exists to put the route to them had not been shown yet.

The reader already discounts a refused route (我现在不要化学合成) and one placed out of
scope ("recombinant expression is outside this project"). A condition is the same kind of
mention and was the one it still counted.
"""
from __future__ import annotations

import pytest

from studio.pipeline import _route_named_in, _the_route_they_chose, the_route_is_the_researchers


def said(text):
    """A snapshot whose only researcher word on production is this sentence."""
    return {"messages": [{"role": "user", "text": text}], "questions": [],
            "research_items": [{"kind": "generation"}], "deliveries": []}


# The live sentence, then the shapes a researcher reaches for when they are asking rather
# than deciding: an English conditional, a question, and the Chinese equivalents.
CONDITIONAL = [
    "Please take this through to the bench handoff: the production route with a plasmid map if recombinant.",
    "Tell me whether recombinant expression is even feasible for a peptide this cationic.",
    "In case chemical synthesis is too expensive, what would the alternative cost?",
    "如果是重组表达，请一并给我质粒图。",
    "我还不确定是否要走化学合成。",
]

# And the shapes that ARE a decision, including one where the condition qualifies what
# follows the route rather than the choice of it.
CHOSEN = [
    ("Use recombinant expression.", "recombinant expression"),
    ("If you can, use recombinant expression.", "recombinant expression"),
    ("Use recombinant expression if the yield is too low to buy.", "recombinant expression"),
    ("Go with chemical synthesis.", "chemical synthesis"),
    ("就用重组表达。", "重组表达"),
]


@pytest.mark.parametrize("text", CONDITIONAL)
def test_a_conditional_mention_names_no_route(text):
    assert _route_named_in(text) == "", (
        "a route inside a condition is a question about it, not an answer: " + text)
    assert _the_route_they_chose(said(text)) == ""
    assert not the_route_is_the_researchers(said(text)), (
        "and the gate that lets production work through must still see nobody has chosen")


@pytest.mark.parametrize("text,route", CHOSEN)
def test_a_decision_is_still_read_as_one(text, route):
    assert _route_named_in(text) == route, (
        "the fix must not cost the reader a route a researcher actually named: " + text)
    assert _the_route_they_chose(said(text)) == route


def test_the_live_sentence_does_not_refuse_the_other_route():
    """The consequence that made this worth fixing, asserted where it was imposed.

    tools.py refuses a synthesis order outright once expression is "chosen". On the live
    sentence it would have refused the researcher their own open question.
    """
    from studio.tools import StudioTools

    snapshot = said(CONDITIONAL[0])
    assert _the_route_they_chose(snapshot) not in StudioTools.__dict__.get("_EXPRESSION_ROUTES", {
        "recombinant expression", "cell-free expression", "重组表达", "无细胞表达"}), (
        "the refusal keys off this value; a conditional must never reach it")


# --- An English refusal is a refusal ---------------------------------------------------

def test_an_english_refusal_is_not_a_choice():
    """The refusal window was four characters, which fits 不要重组表达 and no English
    sentence ever written. Every ordinary refusal was recorded as that route having been
    CHOSEN, and the synthesis-order guard then refused the researcher's own request with
    "the researcher chose expression" to someone who had just said they could not.
    """
    for said in ("Our lab cannot do recombinant expression.",
                 "We do not want recombinant expression; we will order from a vendor.",
                 "We have no capacity for recombinant expression this term.",
                 "I don't think recombinant expression is right for us.",
                 "We are unable to run recombinant expression here.",
                 "Please avoid recombinant expression.",
                 "We never do recombinant expression in this lab."):
        assert _route_named_in(said) == "", said


def test_a_refusal_in_an_earlier_clause_has_closed():
    """The window is bounded by the clause, like the conditional reader beside it, so a
    negation about something else does not swallow the route that follows it."""
    for said, want in (("We have no plasmid yet, so use recombinant expression.", "recombinant expression"),
                       ("There is no rush; go with recombinant expression.", "recombinant expression"),
                       ("We cannot do chemical synthesis, so recombinant expression please.", "recombinant expression"),
                       ("Let's go with recombinant expression.", "recombinant expression")):
        assert _route_named_in(said) == want, said


def test_the_chinese_window_stays_tight():
    """不 is everywhere in ordinary Chinese, so its window is the characters that touch the
    route. Widening it to the clause, as the English one needs, would read 我们不缺钱，用重组表达
    as a refusal of the route it chooses."""
    assert _route_named_in("不要重组表达") == ""
    assert _route_named_in("我们做不了重组表达") == ""
    assert _route_named_in("我们不缺钱，用重组表达") == "重组表达"
    assert _route_named_in("预算不是问题 用重组表达") == "重组表达"
