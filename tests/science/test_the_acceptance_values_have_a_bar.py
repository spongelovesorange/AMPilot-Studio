"""The order form demanded five things from the vendor and never said what would be acceptable.

Purity, chiral purity, measured net peptide content, residual counter-ion and a mass spectrum.
A researcher was told to ask for all five, given a number for some of them buried in prose, and
given nowhere to write any answer down. The bars themselves were written out eight times across
two files -- "< 1.0 % D-isomer" alone -- so they were five claims in nine voices.

Nothing here stores a certificate value. A CoA number belongs to a BATCH of powder rather than
to a candidate: resynthesise the same sequence and the net content is different. The
measurements table has no column for a lot, and inventing one to hold five numbers nobody has
asked to query would be a schema built ahead of its use.
"""
from __future__ import annotations

import pathlib

import pytest

from amp.bench.synthesis_order import sequence_annotations
from amp.bench.synthesis_risk import (ACCEPTANCE_BARS, acceptance_checklist, net_peptide_content,
                                      racemisation_risk)

PEPTIDE = "KWKLFKKIGDGKFLHSAKKFGKAFVGEIMNS"
REPO = pathlib.Path(__file__).resolve().parents[2]


def test_every_bar_has_a_source_and_both_languages():
    """A bar with no basis is a number a researcher cannot defend to a vendor or a reviewer."""
    for bar in ACCEPTANCE_BARS:
        for field in ("ask_en", "ask_zh", "bar_en", "bar_zh",
                      "basis_en", "basis_zh", "cost_en", "cost_zh"):
            assert bar.get(field), f"{bar['key']} is missing {field}"
    # Declared where it is a convention, cited where it is a finding -- never silent about
    # which it is.
    purity = next(b for b in ACCEPTANCE_BARS if b["key"] == "purity")
    assert "Declared" in purity["basis_en"]
    chirality = next(b for b in ACCEPTANCE_BARS if b["key"] == "chirality")
    assert "Hibino" in chirality["basis_en"] and "Han et al." in chirality["basis_en"]
    assert "Sikora" in next(b for b in ACCEPTANCE_BARS if b["key"] == "net_content")["basis_en"]
    assert "Erckes" in next(b for b in ACCEPTANCE_BARS if b["key"] == "counterion")["basis_en"]


def test_the_d_isomer_bar_has_one_definition_the_order_form_reads_from():
    """It was written out eight times in two files, plus a ninth copy in acceptance_bar.

    Counting string literals is the wrong guard -- it cannot tell the one real definition from
    a comment explaining the consolidation, and an earlier version of this test failed on its
    own docstring. What matters is the WIRING: change the table, and every place that quotes
    the bar has to change with it. So the table is edited and the order form is re-rendered.
    """
    chirality = next(b for b in ACCEPTANCE_BARS if b["key"] == "chirality")
    original_en, original_zh = chirality["bar_en"], chirality["bar_zh"]
    try:
        chirality["bar_en"] = "< 0.5 % D-isomer"
        chirality["bar_zh"] = "D-异构体 < 0.5%"
        markers = sequence_annotations([PEPTIDE[:-1] + "C"])[0]["markers"]
        racemisation = [m for m in markers if m["kind"] == "racemisation"]
        assert racemisation, "the probe sequence must carry a racemisation site"
        for marker in racemisation:
            assert "0.5 %" in marker["detail_en"], marker["detail_en"]
            assert "0.5%" in marker["detail_zh"], marker["detail_zh"]
        # And the vendor-notes row, which had two more copies of its own.
        from amp.bench.synthesis_order import sequence_specific_fields
        risks = next(f for f in sequence_specific_fields([PEPTIDE[:-1] + "C"])
                     if f.key == "sequence_specific_risks")
        assert "0.5 %" in risks.value_en and "0.5%" in risks.value_zh
        # The ninth copy next door reads from the same table.
        assert "0.5 %" in racemisation_risk("ACDH")["acceptance_bar"]
    finally:
        chirality["bar_en"], chirality["bar_zh"] = original_en, original_zh

    # Restored, so the shipped text is the shipped text.
    assert "1.0 %" in racemisation_risk("ACDH")["acceptance_bar"]


def test_the_net_content_row_does_not_disagree_with_the_card_above_it():
    """net_peptide_content defaults to TFA; every caller on this card uses acetate.

    Recomputing the fraction inside the checklist instead of being handed the one already on
    the card would put two different percentages for one quantity on one screen -- 68 % against
    80 % for the same peptide. The fraction is therefore passed in.
    """
    annotation = sequence_annotations([PEPTIDE], gross_mg=6.7)[0]
    row = next(r for r in annotation["acceptance"] if r["key"] == "net_content")
    shown = round(annotation["theoretical_peptide_fraction"] * 100)
    assert f"{shown} %" in row["this_candidate_en"]
    assert "acetate" in row["this_candidate_en"]
    # The TFA default really is different, which is why this matters.
    as_tfa = net_peptide_content(PEPTIDE, annotation["mass_da"], counterion="tfa")
    assert abs(as_tfa["theoretical_peptide_fraction"]
               - annotation["theoretical_peptide_fraction"]) > 0.05


def test_the_checklist_needs_a_mass_but_not_a_quantity():
    """`stock` needs something to dissolve; this needs only the molecule.

    Keying it on gross_mg as well would have produced a checklist the backend computes and the
    screen never shows for the five call sites that pass no quantity.
    """
    without_quantity = sequence_annotations([PEPTIDE])[0]
    assert without_quantity["stock"] is None
    assert without_quantity["acceptance"] and len(without_quantity["acceptance"]) == 5


def test_the_identity_row_carries_this_candidates_own_expected_mass():
    """"Matches the expected mass" is not checkable without the expected mass."""
    annotation = sequence_annotations([PEPTIDE], gross_mg=6.7)[0]
    row = next(r for r in annotation["acceptance"] if r["key"] == "identity")
    assert f"{annotation['mass_da']:.2f}" in row["this_candidate_en"]
    assert f"{annotation['mass_da']:.2f}" in row["this_candidate_zh"]


def test_the_saved_document_carries_the_checklist_with_a_column_to_answer_in():
    """It is the copy a researcher prints or forwards, so the answer column is part of it."""
    from studio.reports import _synthesis_order_section

    content = _synthesis_order_section(["AMP-1"], False, length=31, cysteines=0, said="",
                                       decided_route="chemical_synthesis", sequences=[PEPTIDE])
    assert "Acceptance checklist" in content
    assert "Vendor's answer" in content
    assert content.count("[    ]") == len(ACCEPTANCE_BARS)
    # The expression route orders nothing from a peptide vendor, so it gets no checklist.
    expression = _synthesis_order_section(["AMP-1"], False, length=400, cysteines=0, said="",
                                          decided_route="recombinant_expression", sequences=[PEPTIDE])
    assert "Acceptance checklist" not in expression


def test_the_form_is_ordered_by_when_the_decision_happens():
    """The flat list ended with the rows a vendor will not raise, after a storage instruction.

    purity, salt form, net content, termini, QC, quantity, lead time, format, and only then the
    sequence-derived notes. Someone filling it top to bottom committed to a purity grade and a
    salt form before learning there was an Asp-Gly in the sequence, and met the termini row --
    which gates the mass, the charge and the resin -- fourth.
    """
    from amp.bench.synthesis_order import ORDER_OF_THE_FORM, synthesis_order

    spec = synthesis_order(candidate_count=2,
                           sequences=["KWKLFKKIGDGKFLHSAKKFGKAFVGEIMNS", "GIGKFLHSAKKFGKAFVGEIMNSDGAA"])
    keys = [entry.key for entry in spec.fields]
    assert keys[0] == "termini", "what the molecule is comes before anything computed from it"
    assert keys[1] == "sequence_specific_risks", "the rows a vendor will not raise come first"
    assert keys.index("format") > keys.index("qc_documents"), "storage is an arrival concern"
    assert [entry.segment for entry in spec.fields] == sorted(
        (entry.segment for entry in spec.fields),
        key=lambda s: ["molecule", "order", "arrival"].index(s)), "segments do not interleave"

    # The tuple must name every key the form can emit, or a field would fall to the end
    # silently. The fallback exists so a new row is misplaced rather than lost; this keeps it
    # unused.
    declared = {key for key, _ in ORDER_OF_THE_FORM}
    assert set(keys) <= declared, f"not placed in ORDER_OF_THE_FORM: {set(keys) - declared}"


def test_a_segment_with_no_rows_is_printed_by_neither_surface():
    """An empty fourth segment for the plate was considered and dropped.

    The interface omits an empty group while the report would print its heading, so the two
    surfaces would disagree about which sections exist -- which is the defect being fixed,
    reintroduced one level up. Every declared segment must therefore actually hold rows.
    """
    from amp.bench.synthesis_order import ORDER_OF_THE_FORM, ORDER_SEGMENTS

    placed = {segment for _, segment in ORDER_OF_THE_FORM}
    for segment in ORDER_SEGMENTS:
        assert segment["key"] in placed, f"{segment['key']} has no fields and would print empty"
        for field in ("title_en", "title_zh", "note_en", "note_zh"):
            assert segment[field], f"{segment['key']} is missing {field}"


def test_no_row_points_at_another_by_position():
    """Two rows cross-referenced their neighbours, and reordering would have broken both.

    One said "the termini row below says what to ask the vendor to look for" -- the wrong row,
    since the termini row says nothing about LC-MS -- and another said "the row above", which
    after the flat ordering was a storage instruction.
    """
    source = (REPO / "backend" / "amp" / "bench" / "synthesis_order.py").read_text()
    for phrase in ("the row above says", "the row below says", "上一行才要", "下一行"):
        # Allowed only where the text explains that the positional form was wrong.
        for index in range(len(source)):
            index = source.find(phrase, index)
            if index < 0:
                break
            window = source[max(0, index - 200):index + 200]
            assert "wrong row" in window or "reordered" in window, (
                f"{phrase!r} points at a position rather than naming the row")
            break
