"""The order form, for the question that got a value nobody could enter.

A first-time user with three designed peptides and a budget for two asked what to put on
the synthesis company's form for purity, salt form and capping. Purity and capping came
back as concrete values. Salt form came back as "the same salt form" -- and that field is
a dropdown reading TFA salt / acetate salt / HCl salt.
"""
from __future__ import annotations

import pytest

from amp.bench.synthesis_order import TYPICAL_NET_PEPTIDE_CONTENT, TYPICAL_PURITY, synthesis_order

BY_KEY = lambda spec: {entry.key: entry for entry in spec.fields}


def test_the_salt_form_field_gives_a_value_that_can_be_selected():
    entry = BY_KEY(synthesis_order())["salt_form"]
    for text in (entry.value_en, entry.value_zh):
        assert "acetate" in text.lower() or "醋酸盐" in text
    # And the instinct behind "the same salt form" is kept, with its reason.
    assert "same salt form" in entry.value_en
    assert "同一种盐型" in entry.value_zh
    assert "peptide-specific" in entry.why_en
    assert entry.reference


def test_the_two_fields_that_decide_whether_the_mic_means_anything_are_present():
    keys = BY_KEY(synthesis_order())
    assert "net_peptide_content" in keys
    assert "qc_documents" in keys
    npc = keys["net_peptide_content"]
    assert "gross weight x net peptide content x HPLC purity" in npc.why_en
    assert "two-fold" in npc.cost_en


def test_every_field_states_a_value_a_reason_and_a_cost_in_both_languages():
    for entry in synthesis_order().fields:
        for text in (entry.field_en, entry.field_zh, entry.value_en, entry.value_zh,
                     entry.why_en, entry.why_zh, entry.cost_en, entry.cost_zh):
            assert text and text.strip()
        # Sentences that were cut off mid-clause shipped once; a closing character is cheap to check.
        assert entry.cost_zh.rstrip()[-1] in "。」）"


def test_the_quantity_is_arithmetic_from_the_plate_and_says_so():
    spec = synthesis_order(candidate_count=2, top_concentration_ug_per_ml=128.0,
                           stock_ml=1.0, replicates=3)
    entry = BY_KEY(spec)["quantity"]
    # 128 ug/mL top well x10 stock x 1 mL x 3 sets = 3.84 mg net; / (0.6 x 0.95) = 6.7 mg gross.
    expected = (128.0 * 10.0 * 1.0 * 3) / 1000.0 / (TYPICAL_NET_PEPTIDE_CONTENT * TYPICAL_PURITY)
    assert f"{round(expected, 1):g} mg" in entry.value_en
    assert "2 candidates" in entry.value_en
    assert entry.computed_from_en and "net peptide content" in entry.computed_from_en


def test_a_higher_top_concentration_costs_more_peptide():
    low = BY_KEY(synthesis_order(top_concentration_ug_per_ml=64.0))["quantity"].value_en
    high = BY_KEY(synthesis_order(top_concentration_ug_per_ml=256.0))["quantity"].value_en
    assert low != high


def test_the_capping_answer_matches_what_was_actually_computed():
    entry = BY_KEY(synthesis_order())["termini"]
    assert "free N-terminus, free C-terminus" in entry.value_en
    assert "pI" in entry.why_en


def test_the_spec_serialises_for_the_tool():
    data = synthesis_order().as_dict()
    assert data["headline_zh"] and data["headline_en"]
    assert {entry["key"] for entry in data["fields"]} >= {
        "purity", "salt_form", "net_peptide_content", "termini", "qc_documents", "quantity", "format"}


def test_every_field_names_the_basis_for_what_it_tells_the_researcher():
    """Six of the eight fields cited nothing, and no test asked them to.

    This repository's bar is that a number a researcher acts on names the published method it
    came from or is declared a heuristic. The order form was the one deliverable not holding to
    it: purity, net peptide content, termini, QC documents, quantity and format all asserted
    values -- including "net peptide content is routinely 50-80 %" and "TFA can be 10-45 %" --
    with no source at all, and two of those turned out to be a named vendor's service page
    rather than a measurement.

    A declaration counts. "This is arithmetic, not a literature value" is a basis; silence is
    not. What this test forbids is a field that states a figure and says nothing about where it
    came from.
    """
    for entry in synthesis_order(sequences=["GIGKFLDGAKKFGKAFVKILKK"]).fields:
        assert entry.reference.strip(), f"{entry.key} states a value with no basis"
        # A bare author-and-year is not enough to check: a reader has to be able to find it.
        if not entry.reference.startswith("Declared"):
            assert ("DOI" in entry.reference or "doi" in entry.reference
                    or "vendor" in entry.reference.lower()
                    or any(token in entry.reference for token in ("et al.", "Int J", "ChemBioChem"))), (
                f"{entry.key} cites something that cannot be looked up: {entry.reference[:80]}")


def test_the_unsourced_vendor_numbers_name_their_vendor():
    """Two figures were presented as general facts and belong to specific companies.

    "Synthesis vendors state a wider range" is not attribution, and the 45 % end of that range
    had no independent corroboration when it was looked for. A reader has to be able to tell a
    measurement from a price list.
    """
    by_key = BY_KEY(synthesis_order())
    net = by_key["net_peptide_content"]
    assert "GenScript" in net.reference
    assert "vendor documentation" in net.reference
    assert "no independent corroboration" in net.reference
    assert "LifeTein" in by_key["salt_form"].cost_en
