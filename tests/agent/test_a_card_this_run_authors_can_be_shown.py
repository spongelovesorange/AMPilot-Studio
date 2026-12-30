"""Every card the server writes itself has to survive the schema that presents it.

A researcher reached the production route and the run stopped there. The card was never
shown; what they got instead was a box reading "Some questions could not be shown as cards
-- Option 2 has 407 characters in its description. The limit is 360. Retrying the same card
won't fix this." Formulation stayed 0/3, the bench handoff 0/2, the run ended at 7 of 12
steps, and there was nothing they could click to go on.

Nothing was wrong with the model. `production_question` is written by this repository, and
its English option for recombinant expression was a hard-coded literal of exactly 407
characters against the 360 the card allows. The Chinese branch of the same option says the
same things in 133, so every Chinese run was fine and the fault was invisible in a Chinese
thread. It was not intermittent and it was not a model failure: every English run that
reached that stage hit it, and no retry could ever clear it, because a retry asks the model
to rewrite a string the model did not write.

Three guards were already in place and all three passed over it. The tool schema declared
maxLength 360 and never saw a server-authored card before the model submitted it.
`revise_input_needs` enforced 360 and only ever ran on needs the model recorded. And
`test_the_english_question_carries_the_same_facts` built that very string and asserted the
facts inside it -- reading all 407 characters without once measuring them.

So this is measured at the call site: the card is built by the real builder, carried through
`the_needs_the_stages_imply` the way the delivery loop carries it, assembled into exactly the
`ask_researcher` arguments the loop submits, and handed to the same validator that refused
the live one. Over both languages, because one of them was fine for months, and over the
sizes a researcher asks for by name, because the shortlist panel went over at five.
"""
import pytest

from studio.input_needs import CARD_LIMITS, fits_on_a_card, the_needs_the_stages_imply
from studio.next_step import (THE_STAGES_THAT_ASK, production_question, screening_question,
                              shortlist_question)
from studio.tools import TOOL_SPECS, StudioTools

SEQUENCES = ["KLTGAGKGIPKVASALK", "SLFSDVKKKLADAAKKSAPG", "QIIDGMSKIGSKFTEI",
             "DINAKKLAKKRGSKSLA", "DVMKSIRAAVKTVLKR", "FIGLFGYKEKRKSKKG",
             "GKGAIGKMAWKDVIRDLGRGI", "AKDILRKTANKAGNFAHKLINEL",
             "GIDQILSEQMKGELKKTIEERKKK", "SIVDIGKDQLKNILAESIGSRRK"]


def a_chemistry(longest=24, charge=7.0, count=3, **chemistry):
    """An evaluation at the shape the production card reads: per-candidate chemistry."""
    base = {"canonical_sequence": "[sequence retained locally]",
            "residue_alphabet": "standard_amino_acids", "chirality": "L_amino_acids",
            "cyclization": "linear", "disulfide_bonds": [], "modifications": [], **chemistry}
    return {"research_items": [{"id": "research_anevaluation", "kind": "evaluation", "payload": {
        "summary": [{"candidate_id": "AMP-0ebe4e-%03d" % n, "length": longest - n,
                     "net_charge_at_ph_7_4": charge - n} for n in range(count)],
        "candidates": [{"candidate_id": "AMP-0ebe4e-%03d" % n,
                        "dossier": {"candidate_dossier": {"candidate_chemistry": base}}}
                       for n in range(count)]}}],
            "questions": [], "messages": [], "decisions": [], "artifacts": []}


def a_batch(n=10):
    """An evaluation at the shape the shortlist card reads: summary rows plus predictions."""
    rows, candidates = [], []
    for i, sequence in enumerate(SEQUENCES[:n], start=1):
        cid = "AMP-0ebe4e-%03d" % i
        rows.append({"candidate_id": cid, "length": len(sequence),
                     "charge": 3.0 + i * 0.4, "charge_ph": 7.4})
        candidates.append({"candidate_id": cid, "sequence": sequence, "predictions": [
            {"task": "MIC", "prediction_type": "regression", "value": 12.0,
             "model_name": "mic_baseline", "held_out_rank_correlation": 0.42},
            {"task": "HC50 hemolysis", "prediction_type": "regression",
             "value": {"hc50_uM": 12.0 * (2 + i)},
             "model_name": "hc50_external", "held_out_rank_correlation": 0.41}]})
    return {"research_items": [{"id": "research_eval", "kind": "evaluation",
                                "payload": {"summary": rows, "candidates": candidates}}],
            "questions": [], "messages": [], "decisions": [], "artifacts": []}


def present(card, key):
    """Put a server-authored card through the path that actually presents it.

    `the_needs_the_stages_imply` is where a stage's card becomes a need, and the delivery
    loop in studio.agent assembles these exact arguments from that need. Validated by the
    tool's own validator, which is what produced "Invalid tool arguments at
    options/1/description: maxLength=360, got 407" on the live run.
    """
    assert card, "the builder returned no card, so this case checks nothing"
    assert card.get("asks_about"), \
        "a card with no asks_about is dropped before it is ever presented; this case would pass vacuously"
    needs = the_needs_the_stages_imply(
        {"stage_questions": [{"key": key, "needs_the_researcher": True, **card}]})
    assert len(needs) == 1
    need = needs[0]
    StudioTools.validate_arguments("ask_researcher", {
        "input_id": need["id"], "question": need["question"],
        "why_it_matters": need["why_it_matters"], "options": need.get("options", []),
        "question_kind": need.get("question_kind", "clarification"),
        "recommendation": need.get("recommendation", ""),
        "decision_context": "The evidence this turn put in front of the choice."})
    return need


CHEMISTRIES = {
    "highly cationic": dict(charge=9.0),
    "modest charge": dict(charge=3.0),
    "a ribosome cannot make it": dict(chirality="D_amino_acids"),
    "post-translationally modified": dict(modifications=["C-terminal amidation"]),
    "cyclic": dict(cyclization="head_to_tail"),
    "non-standard residues": dict(residue_alphabet="contains_non_standard"),
}


@pytest.mark.parametrize("chinese", [True, False], ids=["zh", "en"])
@pytest.mark.parametrize("chemistry", list(CHEMISTRIES), ids=list(CHEMISTRIES))
def test_the_production_route_card_can_be_shown(chinese, chemistry):
    """The one that broke. Every branch of it, in both languages."""
    card = production_question(a_chemistry(**CHEMISTRIES[chemistry]), chinese=chinese)
    present(card, "production")


@pytest.mark.parametrize("chinese", [True, False], ids=["zh", "en"])
@pytest.mark.parametrize("asked_for", [None, 2, 3, 5, 8])
def test_the_shortlist_card_can_be_shown_at_any_panel_size(chinese, asked_for):
    """The panel size comes from the researcher's own words and reaches eight.

    At five the English description was 418 characters and at eight 622, so asking for a
    panel by name was the thing that made the card unaskable -- on the stage this repository
    calls the one decision that costs money and weeks.
    """
    snapshot = a_batch()
    if asked_for:
        snapshot["messages"] = [{"role": "user", "id": "m1",
                                 "text": "keep exactly %d" % asked_for}]
    card = shortlist_question(snapshot, chinese=chinese)
    need = present(card, "shortlist")
    described = " ".join(option["description"] for option in need["options"])
    assert "AMP-0ebe4e-" in described, \
        "the panel has to name its candidates, or an answer records no shortlist"


def a_screening_batch(selectivity, with_mic=True, n=12):
    """A batch whose predictions put candidates above the bars the card offers."""
    rows, candidates = [], []
    for i in range(1, n + 1):
        cid = "AMP-0ebe4e-%03d" % i
        sequence = SEQUENCES[(i - 1) % len(SEQUENCES)]
        rows.append({"candidate_id": cid, "length": len(sequence),
                     "charge": 3.0 + i * 0.3, "charge_ph": 7.4})
        predictions = []
        if with_mic:
            predictions.append({"task": "MIC", "prediction_type": "regression", "value": 4.0 + i,
                                "model_name": "mic_baseline", "held_out_rank_correlation": 0.42})
            predictions.append({"task": "HC50 hemolysis", "prediction_type": "regression",
                                "value": {"hc50_uM": (4.0 + i) * selectivity},
                                "model_name": "hc50_external", "held_out_rank_correlation": 0.41})
        candidates.append({"candidate_id": cid, "sequence": sequence, "predictions": predictions})
    return {"research_items": [{"id": "research_eval", "kind": "evaluation",
                                "payload": {"summary": rows, "candidates": candidates}}],
            "questions": [], "messages": [], "decisions": [], "artifacts": []}


@pytest.mark.parametrize("chinese", [True, False], ids=["zh", "en"])
@pytest.mark.parametrize("selectivity", [1.0, 3.0, 7.0, 25.0])
@pytest.mark.parametrize("with_mic", [True, False])
def test_the_screening_card_never_offers_more_bars_than_a_card_holds(chinese, selectivity, with_mic):
    """Five options against a card that takes three, refused on a live run.

    A batch with candidates above every ratio built one option per ratio, one for the median
    predicted MIC and one for "no filter": five, and ask_researcher answered "Invalid tool
    arguments at options: maxItems=3, got 5". The turn paid for the refusal and then the model
    picked which of the server's computed bars to drop, so the menu the researcher saw was not
    the one this run worked out. The mirror case is just as unpresentable: with no distribution
    and no predicted MIC only "no filter" is built, and one option is not a choice.

    This card is never carried by `the_needs_the_stages_imply` -- it has no asks_about -- so it
    reaches the researcher by the model copying it out of next_step, which is why it is checked
    against the tool schema directly rather than through the need.
    """
    assert "screening" in THE_STAGES_THAT_ASK, "the stage that this card belongs to"
    card = screening_question(a_screening_batch(selectivity, with_mic), chinese=chinese)
    if card is None:
        return  # nothing to screen against; the card stands down rather than asking nothing
    assert 2 <= len(card["options"]) <= CARD_LIMITS["options"]
    StudioTools.validate_arguments("ask_researcher", {
        "question": card["question"], "why_it_matters": card["why_it_matters"],
        "options": card["options"], "question_kind": "decision",
        "decision_context": "The distribution this batch actually has."})


def test_the_screening_card_keeps_the_bars_it_cannot_offer_as_options():
    """Dropping an option must not drop what it told the researcher.

    Three ratios are computed and one is offered. The looser ones are the difference between
    "2 of 12 clear it" and knowing that a weaker bar keeps 9 -- so they are named in the option
    rather than silently discarded, and any other number goes in the free-text box.
    """
    card = screening_question(a_screening_batch(25.0), chinese=False)
    selectivity = card["options"][0]["description"]
    assert "Looser bars:" in selectivity and ">= 2 keeps" in selectivity
    assert card["options"][0]["label"] == "Selectivity index >= 10", "the strictest bar that still leaves something"


def test_the_screening_card_says_why_it_stopped_the_researcher():
    """Built under a name nothing read, so the reason never reached the card."""
    for chinese in (True, False):
        card = screening_question(a_screening_batch(7.0), chinese=chinese)
        assert card["why_it_matters"].strip()
        assert "why_now" not in card


def test_the_expression_option_still_says_what_expression_costs():
    """Shortening it must not be how the host cost quietly left the card.

    These are the facts a researcher finds out late -- that the host is hostile to the very
    peptide, and that cleaving the fusion off does not give back the designed N-terminus.
    """
    expression = production_question(a_chemistry(), chinese=False)["options"][1]["description"]
    assert "toxic to E. coli" in expression and "proteases" in expression
    assert "His6-SUMO-TEV" in expression and "scar" in expression
    assert "N-terminus" in expression


def test_the_english_route_card_is_the_one_that_was_refused():
    """Pinned to the live failure, by its own numbers rather than by a passing call.

    `production_question(..., chinese=False)` returned an option of 407 characters against
    a limit of 360 on every English run. A test that only called it passed throughout.
    """
    card = production_question(a_chemistry(), chinese=False)
    assert len(card["options"][1]["description"]) <= CARD_LIMITS["description"]
    assert len(card["options"][1]["description"]) != 407


def test_the_schema_and_the_validator_hold_the_same_limits():
    """Two copies of a number are how 407 and 360 lived in one repository.

    studio.tools exports the schema to MCP and Codex unchanged, so it cannot simply read
    CARD_LIMITS at every point; this is what keeps the copies from drifting apart.
    """
    options = next(spec for spec in TOOL_SPECS
                   if spec["name"] == "ask_researcher")["parameters"]["properties"]
    assert options["question"]["maxLength"] == CARD_LIMITS["question"]
    assert options["why_it_matters"]["maxLength"] == CARD_LIMITS["why_it_matters"]
    assert options["recommendation"]["maxLength"] == CARD_LIMITS["recommendation"]
    assert options["options"]["maxItems"] == CARD_LIMITS["options"]
    item = options["options"]["items"]["properties"]
    assert item["label"]["maxLength"] == CARD_LIMITS["label"]
    assert item["description"]["maxLength"] == CARD_LIMITS["description"]


def test_a_field_that_fits_is_left_exactly_as_written():
    assert fits_on_a_card("short enough", 360) == "short enough"
    assert fits_on_a_card("", 360) == ""
    assert fits_on_a_card(None, 360) == ""


def test_an_overlong_field_is_trimmed_rather_than_refused():
    """The net under the builders. A trimmed option is a card; a refused one is a dead run."""
    sentences = "One sentence here. Two sentences here. " * 20
    trimmed = fits_on_a_card(sentences, 100)
    assert len(trimmed) <= 100
    assert trimmed.endswith("…"), "a field that stops early has to say that it does"
    assert trimmed.startswith("One sentence here. Two sentences here.")
    one_long_word = "x" * 500
    assert len(fits_on_a_card(one_long_word, 100)) <= 100
    words = "alpha beta gamma delta epsilon " * 20
    cut = fits_on_a_card(words, 100)
    assert len(cut) <= 100 and not cut.rstrip("…").endswith(" ")


def test_a_trimmed_field_never_ends_in_half_a_number():
    """A cut at a decimal point publishes a different number, reading as a whole one.

    "predicted selectivity 3.2" trimmed to "predicted selectivity 3." is the failure this
    has to not have: it is the card a researcher picks candidates from, and nothing on it
    would say the value was cut. A full stop between two digits ends no sentence.
    """
    facts = ", ".join("AMP-0ebe4e-%03d (24 aa, net charge +8.5, predicted selectivity 3.2)" % i
                      for i in range(1, 9))
    trimmed = fits_on_a_card("Take these 8 forward: " + facts, 360)
    assert len(trimmed) <= 360
    assert trimmed.endswith("…")
    assert not trimmed.rstrip("…").endswith("3."), trimmed[-60:]
    assert "selectivity 3.…" not in trimmed and "charge +8.…" not in trimmed
    # And a genuine sentence end right after a digit is still a sentence end.
    assert fits_on_a_card("It keeps 9 of 12. " + "x" * 400, 40).startswith("It keeps 9 of 12")


def test_the_trim_is_a_net_and_not_the_way_these_cards_fit():
    """Every shipped card fits before the net touches it.

    If this fails, a builder has grown past the card again and the net is carrying it. The
    run would still work -- that is what the net is for -- but a researcher would be reading
    a sentence that stops early, and the builder is where to fix it.
    """
    cards = [production_question(a_chemistry(**kwargs), chinese=chinese)
             for kwargs in CHEMISTRIES.values() for chinese in (True, False)]
    for size in (None, 2, 3, 5, 8):
        snapshot = a_batch()
        if size:
            snapshot["messages"] = [{"role": "user", "id": "m1", "text": "keep exactly %d" % size}]
        cards += [shortlist_question(snapshot, chinese=chinese) for chinese in (True, False)]
    for card in cards:
        assert card
        for field in ("question", "why_it_matters", "recommendation"):
            value = card.get(field)
            if isinstance(value, str):
                assert len(value) <= CARD_LIMITS[field], (field, len(value), card["question"])
        assert len(card["options"]) <= CARD_LIMITS["options"]
        for option in card["options"]:
            assert len(option["label"]) <= CARD_LIMITS["label"]
            assert len(option["description"]) <= CARD_LIMITS["description"], \
                (len(option["description"]), option["label"])
