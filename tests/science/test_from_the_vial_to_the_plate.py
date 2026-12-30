"""The order form stopped at the order.

Between the vial arriving and the first plate sits arithmetic nothing in this repository did
for the researcher, and the two numbers it needs were already computed and only displayed: the
peptide fraction of the powder and the molecular weight. These tests hold that step to the
numbers, and hold the order quantity to covering the assays the pipeline itself predicts.
"""
from __future__ import annotations

import pytest

from amp.bench.synthesis_order import (HAEMOLYSIS_TOP_UG_PER_ML, _quantity,
                                       amidation_the_researcher_asked_for, assay_arms,
                                       sequence_annotations, synthesis_order)
from amp.bench.synthesis_risk import how_to_make_the_stock
from amp.bench.translation_risk import micromolar_to_ug_per_ml, ug_per_ml_to_micromolar

# A real cationic AMP with an Asp, a His and a Met, so the markers fire.
PEPTIDE = "KWKLFKKIGDGKFLHSAKKFGKAFVGEIMNS"


def by_key(spec):
    return {field["key"]: field for field in spec.as_dict()["fields"]}


def test_the_plate_is_stated_in_the_units_the_prediction_is_in():
    """The pipeline predicts MIC in uM and plans the plate in ug/mL, and nothing converted.

    A researcher reading a predicted MIC of 200 uM and a form that says "top well 128 ug/mL"
    has no way to see that for a 3.5 kDa peptide the plate stops at about 36 uM -- well under
    the prediction. The plate then returns "> 128 ug/mL": a right-censored row, which is the
    kind of record that made 513 of this repository's own haemolysis measurements unusable as
    training labels. Teaching the regressor to survive censored labels and then shipping a plan
    that manufactures them would be the two halves of one session disagreeing.
    """
    annotation = sequence_annotations([PEPTIDE], gross_mg=6.7, top_ug_per_ml=128.0)[0]
    stock = annotation["stock"]
    assert stock["top_well_ug_per_ml"] == 128.0
    # Converted with the FREE BASE mass, which is what the moles are.
    assert stock["top_well_um"] == pytest.approx(
        ug_per_ml_to_micromolar(128.0, annotation["mass_da"]), abs=0.1)
    assert stock["top_well_um"] < 50.0, "a 3.5 kDa peptide's 128 ug/mL top well is about 36 uM"


def test_the_conversion_has_one_definition_and_round_trips():
    """Both directions live in one module, because two conventions is how they diverge."""
    assert ug_per_ml_to_micromolar(128.0, 3541.27) == pytest.approx(36.15, abs=0.01)
    back = micromolar_to_ug_per_ml(ug_per_ml_to_micromolar(128.0, 3541.27), 3541.27)
    assert back == pytest.approx(128.0, abs=1e-9)
    # Guarded, not crashing, on the inputs a half-built candidate actually has.
    assert ug_per_ml_to_micromolar(0, 3541.27) is None
    assert ug_per_ml_to_micromolar(128.0, 0) is None
    assert ug_per_ml_to_micromolar(None, 3541.27) is None


def test_what_to_weigh_is_not_the_nominal_amount():
    """Gross weight x peptide fraction x purity, solved rather than stated a fourth time.

    This equation appears four times in the order form as prose. A researcher who weighs the
    gross figure and dissolves it to the nominal concentration is dosing low by the counter-ion
    and the purity together -- about a quarter for an acetate salt at 95 % -- which reads as a
    weak peptide rather than as a dilution error.
    """
    stock = how_to_make_the_stock(PEPTIDE, 3541.27, 6.7, 128.0)
    assert stock["peptide_mg"] == pytest.approx(6.7 * stock["peptide_fraction"] * 0.95, abs=1e-3)
    assert stock["peptide_mg"] < 6.7, "the powder is not all peptide"
    # The volume is set by the peptide actually present, not by the gross weight.
    assert stock["vehicle_ul"] == pytest.approx(
        stock["peptide_mg"] / (stock["stock_ug_per_ml"] / 1000.0) * 1000.0, abs=0.2)
    # Weigh the vial, do not split it: sub-milligram weighing is where the stated content
    # stops describing what is in the tube.
    assert stock["weigh"] == "the whole vial"
    # The diluent is not restated here; it is a decided assay condition with its own citation.
    assert stock["diluent_is_an_assay_condition"] == "labware"


def test_the_order_covers_the_assays_this_pipeline_predicts():
    """The cost line named the failure and the arithmetic then caused it.

    It said the usual reason a researcher reorders is that "a repeat or a hemolysis control
    cannot be run", while the quantity was sized for one antibacterial plate. A haemolysis arm
    needs MORE peptide per plate, not less, because it runs to a higher top concentration.
    """
    one_plate = _quantity(None, 128.0, 1.0, 3)
    panel = _quantity(None, 128.0, 1.0, 3, organisms=4, haemolysis=True)
    assert panel > one_plate * 5, "four organisms and a haemolysis arm is not a rounding error"

    arms = assay_arms(128.0, 1.0, 3, organisms=4, haemolysis=True)
    assert [arm["key"] for arm in arms] == ["antibacterial", "haemolysis"]
    assert arms[0]["plates"] == 4
    # The haemolysis top well is measured from this repository's own censored HC50 corpus,
    # not assumed, and it is higher than the antibacterial default.
    assert arms[1]["top_ug_per_ml"] == HAEMOLYSIS_TOP_UG_PER_ML > 128.0


def test_the_arm_says_how_many_organisms_it_covers():
    """"Antibacterial MIC" meant "against one organism" and never said so.

    This repository models ONE target organism per piece of research, so the figure is right
    for what the rest of the system assumes and short by a factor of three for the panel a real
    antibacterial screen runs. A researcher testing three strains read "Antibacterial MIC",
    ordered 6.7 mg, and was short on the arm the figure DOES cover -- with nothing in the
    uncovered list to tell them, because organisms were not in it.
    """
    field = by_key(synthesis_order(candidate_count=1))["quantity"]
    assert "1 organism" in field["computed_from_en"]
    assert "1 个菌株" in field["computed_from_zh"]
    # And one more strain is priced, the same way the haemolysis arm is.
    assert "beyond the 1 it is sized for" in field["computed_from_en"]
    assert "each further one adds about" in field["computed_from_en"]

    # The wording has to survive a count that is not one.
    panel = by_key(synthesis_order(candidate_count=1, organisms=3))["quantity"]
    assert "3 organisms" in panel["computed_from_en"]
    assert "beyond the 3 it is sized for" in panel["computed_from_en"]
    assert "第 4 个及以后的菌株" in panel["computed_from_zh"]


def test_the_uncovered_arms_are_named_and_priced():
    """A quantity that silently covers one arm reads as covering the screen."""
    field = by_key(synthesis_order(candidate_count=1))["quantity"]
    assert "does NOT cover" in field["computed_from_en"]
    assert "haemolysis" in field["computed_from_en"]
    # Priced, so the researcher can decide rather than being handed a warning.
    assert "would add about" in field["computed_from_en"]
    # Cytotoxicity is named but deliberately NOT given a number: no measured top
    # concentration exists in this repository to size it from.
    assert "cytotoxicity" in field["computed_from_en"]
    assert "no measured top concentration" in field["computed_from_en"]
    # And the measured input says so where a methods section would look.
    assert "513 censored HC50" in field["reference"]


def test_the_two_quantity_figures_are_reconciled_rather_than_left_to_disagree():
    """0.23 mg and 6.7 mg sat seven lines apart in one saved report, thirty-fold apart.

    Both are right. One is what the wells drink, the other is what has to be weighed and
    dissolved, and nothing said which binds. A reader could only conclude one was a bug.
    """
    field = by_key(synthesis_order(candidate_count=1))["quantity"]
    assert "wells themselves only consume" in field["why_en"]
    assert "NOT what to order" in field["why_en"]
    assert "weigh" in field["why_en"]


def test_an_amide_the_researcher_asked_for_is_not_answered_with_free_termini():
    """The row told them to declare it somewhere that does not exist.

    `candidate_chemistry` reads a `c_terminus` key, no tool schema in this deployment accepts
    one, and the generator emits none -- so it is always a free acid and "declare it in the
    candidate chemistry first" was unfollowable. An instruction a researcher cannot carry out
    is worse than none: they go looking for the field.
    """
    assert amidation_the_researcher_asked_for("这几条要 C 端酰胺化")
    assert amidation_the_researcher_asked_for("make them C-terminal amidated please")
    assert not amidation_the_researcher_asked_for("用重组表达，不订肽")

    asked = by_key(synthesis_order(researcher_said="这几条要 C 端酰胺化"))["termini"]
    assert "amide" in asked["value_en"].lower()
    silent = by_key(synthesis_order(researcher_said=""))["termini"]
    assert "free" in silent["value_en"].lower()
    # Molecular-form evaluation is now supported. With no saved candidates the
    # requested amide is still pending, not silently calculated as a free acid.
    reference = asked["reference"]
    assert "recorded chemistry" in reference
    assert "CANNOT" not in reference
    assert "evaluate it before ordering" in asked["value_en"]


def test_a_c_terminal_cysteine_is_not_answered_with_the_wrong_resin():
    """The remedy was asserted and it was the wrong one.

    `c_terminal_residue_needs_a_different_resin` was computed, read by nothing, and carried a
    comment naming 2-chlorotrityl as "the standard answer". The racemisation is REPORTED on
    trityl resin; what the literature attributes the improvement to is the sulfur protecting
    group. A remedy in the key's own name is how the wrong one gets recommended.
    """
    marker = next(m for m in sequence_annotations([PEPTIDE[:-1] + "C"])[0]["markers"]
                  if m["position"] == len(PEPTIDE))
    assert marker["severity"] == "high", "it has to be raised before synthesis starts"
    assert "protecting group" in marker["detail_en"]
    assert "does not solve" in marker["detail_en"]
    assert "2-chlorotrityl" not in marker["detail_en"]


# Phrases that mean an English sentence fragment was interpolated into a Chinese field, as
# opposed to a technical term that is correctly left in Latin script (Asp-Gly, HPLC, Dmb, uM).
ENGLISH_LEAKS = ("at position", "per candidate", "for the stock", "replicate sets",
                 "divided by", "top well", "the whole vial", "does NOT cover", "would add about")


def test_no_english_sentence_fragments_leak_into_the_chinese_order_form():
    """One English `where` string was interpolated into both branches.

    The Chinese form read "天冬氨酰亚胺：Asp-G at position 10。" -- in the one sentence a
    researcher copies into a message to the vendor. A term like Asp-Gly or HPLC belongs in Latin
    script; a clause does not, and the difference is what this checks.
    """
    spec = synthesis_order(candidate_count=2, sequences=[PEPTIDE, PEPTIDE[:-1] + "C"],
                           organisms=3, haemolysis=True)
    offenders = []
    for field in spec.as_dict()["fields"]:
        for key, value in field.items():
            if not key.endswith("_zh") or not isinstance(value, str):
                continue
            for leak in ENGLISH_LEAKS:
                if leak in value:
                    offenders.append(f"{field['key']}.{key}: {leak!r}")
    assert not offenders, "English clauses in Chinese fields: " + "; ".join(offenders)


def test_the_residue_markers_are_bilingual_in_both_directions():
    """Same check one level down, where the panel reads its text from."""
    for candidate in sequence_annotations([PEPTIDE[:-1] + "C"], gross_mg=6.7):
        for marker in candidate["markers"]:
            assert marker["label_zh"] and marker["detail_zh"]
            for leak in ENGLISH_LEAKS:
                assert leak not in marker["label_zh"], (marker["label_zh"], leak)
                assert leak not in marker["detail_zh"], (marker["detail_zh"], leak)


def test_the_acceptance_rows_are_bilingual_in_both_directions():
    """The acceptance checklist is the newest text on this card and the longest.

    `basis` in particular is a paragraph of literature prose, and shipping it in one language
    would put English citations on the Chinese card -- which is what the leak guard exists for.
    """
    for candidate in sequence_annotations([PEPTIDE], gross_mg=6.7):
        for row in candidate["acceptance"]:
            for field in ("ask_zh", "bar_zh", "basis_zh", "cost_zh"):
                assert row.get(field), f"{row['key']} is missing {field}"
                for leak in ENGLISH_LEAKS:
                    assert leak not in row[field], (row["key"], field, leak)
            if row.get("this_candidate_zh"):
                for leak in ENGLISH_LEAKS:
                    assert leak not in row["this_candidate_zh"], (row["key"], leak)


def test_an_extinction_coefficient_is_not_a_check():
    """`how_to_check_what_arrived` was named for HOW and answered only WHETHER.

    It returned an epsilon and a boolean, so the panel printed "A280  e 5500" and the researcher
    still had no reading to compare their stock against. A = ecl is the check.
    """
    from amp.bench.synthesis_risk import READABLE_A280, how_to_confirm_the_stock

    confirm = how_to_confirm_the_stock(PEPTIDE, 3541.27, 1280.0)
    assert confirm["a280_usable"]
    # Beer-Lambert, checkable by hand: 5500 x 361.5e-6 M x 1 cm.
    assert confirm["expected_a280_neat"] == pytest.approx(5500 * (361.5 / 1e6) * 1.0, abs=0.01)
    # The recommended dilution lands the reading inside the window, and not on its edge: the
    # smallest dilution that merely fits would read 0.99 against a ceiling of 1.0.
    low, high = READABLE_A280
    assert low <= confirm["expected_a280_diluted"] <= high
    assert confirm["expected_a280_diluted"] <= high / 2, "landing on the edge is one slip from useless"
    assert confirm["dilution"] in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000), "a round dilution"


def test_a_peptide_with_no_aromatic_residue_is_told_there_is_no_method():
    """Not a precision problem. For Lys/Arg/Leu-rich AMPs there is no absorbance method at all.

    Saying "unusable" and stopping leaves the researcher with a stock whose concentration rests
    entirely on the balance and the vendor's stated net peptide content -- which is the one
    figure this same order form tells them not to take on trust.
    """
    from amp.bench.synthesis_risk import how_to_confirm_the_stock

    confirm = how_to_confirm_the_stock("GIGKFLHSAKKFGKAFVGEIMNSDGAA", 2781.25, 1280.0)
    assert confirm["a280_usable"] is False
    assert "instead" in confirm and "amino-acid analysis" in confirm["instead"]
    assert confirm["instead_zh"]
    # No reading is offered, because there is none to offer.
    assert "expected_a280_neat" not in confirm


def test_the_stock_block_carries_the_confirmation_step():
    """Weigh, dissolve, confirm, plate -- the third step existed only as a function name."""
    annotation = sequence_annotations([PEPTIDE], gross_mg=6.7, top_ug_per_ml=128.0)[0]
    confirm = annotation["stock"]["confirm"]
    assert confirm["extinction_coefficient_m1cm1"] > 0
    # The window is declared, not cited, and says so where a methods section would look.
    assert "Declared" in confirm["reference"]
    assert "Pace" in confirm["reference"]


def test_the_plate_is_checked_against_the_prediction_it_will_measure():
    """35.6 % of this deployment's evaluated candidates sit above the default top well.

    One thread quoted an order at a 128 µg/mL top well for three researcher-chosen candidates
    whose predicted MICs are 165.1, 139.8 and 235.6 µg/mL. Every one of those plates would have
    returned "> 128": a bound, not a number, for all three of the peptides that were paid for.
    """
    from amp.bench.synthesis_risk import plate_brackets_the_prediction

    # AMP-06a911-001 from that thread: 111.6483 uM at 1478.61892 Da.
    out = plate_brackets_the_prediction(111.6483, 1478.61892, 128.0)
    assert out["predicted_mic_ug_per_ml"] == pytest.approx(165.1, abs=0.1)
    assert out["state"] == "below_prediction"
    assert out["headroom_dilutions"] == 0
    # Doubles the researcher's OWN top well rather than snapping to a power of two: real
    # assays use 100, 200, 300, 400, 500 as often as 128, 256, 512.
    assert out["recommended_top_ug_per_ml"] == 512.0
    assert out["recommendation_changes_the_plate"] is True


def test_headroom_is_measured_on_the_candidate_not_copied_from_the_policy():
    """A number printed beside a candidate has to be a fact about that candidate.

    The minimum headroom this tool asks for is one doubling. Most candidates that clear the bar
    clear it by more, and reporting the policy constant would tell 12.7 % of them they have one
    dilution of room when they have two, three or four.
    """
    from amp.bench.synthesis_risk import plate_brackets_the_prediction

    comfortable = plate_brackets_the_prediction(6.6, 2507.15, 128.0)
    assert comfortable["state"] == "bracketed"
    assert comfortable["headroom_dilutions"] >= 2, "computed, not the policy minimum of 1"
    assert comfortable["recommendation_changes_the_plate"] is False

    # Exactly at the top well: reachable in principle, but the MIC lands in the top well
    # itself, which has nothing above it to confirm the trend.
    at_the_edge = plate_brackets_the_prediction(50.0, 2560.0, 128.0)
    assert at_the_edge["predicted_mic_ug_per_ml"] == pytest.approx(128.0, abs=0.1)
    assert at_the_edge["state"] == "no_headroom"
    assert at_the_edge["headroom_dilutions"] == 0
    assert at_the_edge["recommended_top_ug_per_ml"] == 256.0


def test_no_prediction_means_no_claim():
    """Silence is the default. A candidate with no predicted MIC gets no row at all."""
    annotation = sequence_annotations([PEPTIDE], gross_mg=6.7, top_ug_per_ml=128.0)[0]
    assert annotation["plate_bracket"] is None

    with_prediction = sequence_annotations([PEPTIDE], gross_mg=6.7, top_ug_per_ml=128.0,
                                           predicted_mic_um={PEPTIDE: 60.0})[0]
    assert with_prediction["plate_bracket"]["state"] == "below_prediction"
    # The uM on the stock row and the ug/mL here are converted from the SAME mass, so the two
    # figures on one card cannot disagree.
    assert with_prediction["stock"]["top_well_um"] == pytest.approx(
        ug_per_ml_to_micromolar(128.0, with_prediction["mass_da"]), abs=0.1)


def test_the_measured_assay_ceiling_is_reported_and_never_enforced():
    """The p90 of what published antibacterial assays reach is a signal, not a limit.

    It comes from this repository's own catalogue -- 359 right-censored bacterial MIC entries
    reported in ug/mL, each recording the concentration its plate stopped at. The fungal
    entries are excluded because they run higher and an antibacterial screen is not what they
    measured.
    """
    from amp.bench.synthesis_risk import (MIC_ASSAY_TOP_WELL_P90_UG_PER_ML,
                                          plate_brackets_the_prediction)

    # A very weak candidate: the recommendation still comes, with the caution beside it.
    weak = plate_brackets_the_prediction(400.0, 2500.0, 128.0)
    assert weak["recommended_top_ug_per_ml"] > MIC_ASSAY_TOP_WELL_P90_UG_PER_ML
    assert weak["above_what_assays_reach"] is True
    assert weak["recommended_top_ug_per_ml"], "a recommendation is still made, never withheld"
    assert "359" in weak["reference"] and "p90 512" in weak["reference"]
    # And the heuristic half is declared as one.
    assert "DECLARED" in weak["reference"]


def test_the_sequence_accessor_still_returns_plain_strings():
    """Eight call sites pass string lists into sequence_annotations and str() every element.

    Widening the accessor's return to dicts would have turned every sequence into the text
    "{'sequence': ...}" and normalised that, silently, in both the panel and the saved report.
    """
    import inspect

    from studio.candidates import chosen_candidate_rows, chosen_candidate_sequences

    source = inspect.getsource(chosen_candidate_sequences)
    assert 'row["sequence"]' in source, "the narrow view is derived from the rich one"
    assert "chosen_candidate_rows" in source, "one accessor, two views"
    assert "predicted_mic_um" in inspect.getsource(chosen_candidate_rows)
