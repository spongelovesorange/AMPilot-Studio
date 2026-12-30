"""Which production route a molecule takes, and why, before anyone has to ask.

The owner asked why the Acinetobacter baumannii work never produced a plasmid map. The
answer was correct -- 14-residue linear peptides are made by solid-phase synthesis, and that
route builds no construct -- and the report said so. But the researcher never received the
report, because that turn deadlocked, and the route was never mentioned in the conversation.
So a correct choice was made on their behalf, silently, and the only way to learn a choice
had been made was to ask afterwards.

The existing route menu describes what each route includes and excludes and keys the choice
on "what the wetlab wants". Someone who has never made a peptide does not know what to want.
"""
from __future__ import annotations

import pytest

from amp.bench.synthesis_order import (
    DISULFIDE_FOLDING_CYSTEINES,
    CONVERGENT_SYNTHESIS_LENGTH_LIMIT,
    SOLID_PHASE_LENGTH_LIMIT,
    recommended_route,
    synthesis_order,
)


def test_a_short_linear_peptide_is_synthesised_and_says_there_is_no_plasmid():
    route = recommended_route(length=14, cysteines=0)
    assert route["route"] == "chemical_synthesis"
    assert route["produces_a_plasmid"] is False
    assert "no plasmid and no expression construct" in route["why_en"]
    assert "没有质粒" in route["why_zh"]
    # And what would change the answer, so the choice is legible rather than merely correct.
    assert str(CONVERGENT_SYNTHESIS_LENGTH_LIMIT) in route["why_en"]


def test_length_past_the_solid_phase_limit_moves_to_expression():
    # Past the ROUTINE-QUOTE limit a peptide is still made chemically, by a convergent route;
    # it is past the convergent limit that expression takes over. This assertion used to fire at
    # SOLID_PHASE_LENGTH_LIMIT + 14 = 64 residues, which sent a 64-mer to plasmid construction
    # when fragment condensation or native chemical ligation is what a peptide chemist would do.
    assert recommended_route(length=SOLID_PHASE_LENGTH_LIMIT + 14,
                             cysteines=0)["route"] == "chemical_synthesis"
    route = recommended_route(length=CONVERGENT_SYNTHESIS_LENGTH_LIMIT + 30, cysteines=0)
    assert route["route"] == "recombinant_expression"
    assert route["produces_a_plasmid"] is True
    assert "toxic to the host" in route["why_en"]


def test_a_disulfide_pattern_moves_to_expression():
    assert recommended_route(length=40, cysteines=DISULFIDE_FOLDING_CYSTEINES)["route"] == "recombinant_expression"
    assert recommended_route(length=40, cysteines=2)["route"] == "chemical_synthesis"


def test_gram_scale_moves_to_expression():
    # Quantity no longer forces the route. 800 mg is quoted as routine custom synthesis by every
    # vendor surveyed, and routing on it alone sent an ordinary research order to build a plasmid.
    # What the quantity does now is ask for tiered pricing.
    scaled = recommended_route(length=14, cysteines=0, quantity_mg=800)
    assert scaled["route"] == "chemical_synthesis"
    assert "tiered pricing" in scaled["why_en"] and "800" in scaled["why_en"]


def test_an_uncounted_cysteine_is_not_reported_as_zero():
    """A peptide with four cysteines routed to synthesis on an assumed zero would be a
    confident wrong answer, so not knowing is said rather than filled in."""
    known = recommended_route(length=14, cysteines=0)
    unknown = recommended_route(length=14)
    assert "no cysteines" in known["why_en"]
    assert "不含半胱氨酸" in known["why_zh"]
    assert "does not hold" in unknown["why_en"]
    assert "Check the cysteine count" in unknown["why_en"]
    assert "先确认半胱氨酸数目" in unknown["why_zh"]
    # It still recommends on length; it just says what the recommendation rests on.
    assert unknown["route"] == "chemical_synthesis"


def test_the_route_travels_with_the_order_form():
    spec = synthesis_order(candidate_count=2, length=14, cysteines=0)
    assert spec.route["route"] == "chemical_synthesis"
    assert spec.as_dict()["route"]["produces_a_plasmid"] is False
