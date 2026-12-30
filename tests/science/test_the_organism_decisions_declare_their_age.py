"""The measurement that decides which organism models are served is two retrains old.

`organism_model_decisions.json` records, per target, the paired-bootstrap gain of that
target's own MIC model over the pooled one, and a target is served only where the 95%
interval excluded zero. It was measured on 2026-09-28 and it is written by hand: nothing
regenerates it when the regressors are retrained, and they have been twice since -- the
descriptor corrections on 09-30 and the hydrophobic-moment fix on 10-13, which changed a
model input.

So one card carries two generations of evidence. Klebsiella pneumoniae reports
`metrics.spearman` 0.4352 from the current artifact beside a gain of +0.1245, CI
[+0.009, +0.247], measured when that same model scored 0.5149 -- and the pooled model it was
compared against improved meanwhile. A decision whose interval barely excluded zero cannot be
assumed to survive a drift an order of magnitude larger than its own lower bound.

These tests do not re-decide anything. Re-running the bootstrap requires settling how the
pooled model's training set is kept clear of each target's held-out split, which the stored
method does not record. What they require is that the age is declared and stays accurate, so
the next retrain cannot move a figure without the file saying so.
"""
import json
import pathlib

import pytest

from amp.tools.model_cards import load_predictor_model_cards
from amp.tools.predictors import GAIN_MEASUREMENT_TOLERANCE, pooled_comparison_for

DECISIONS = pathlib.Path(__file__).resolve().parents[2] / (
    "backend/amp/data/model_cards/organism_model_decisions.json")
STALE_KEY = "measured_on_an_earlier_model_of_this_target"


def document():
    return json.loads(DECISIONS.read_text(encoding="utf-8"))


def served_models():
    return [d for d in document()["decisions"] if d.get("served") and d.get("model_name")]


def test_the_file_now_has_a_generator_and_says_when_it_was_re_measured():
    """This file's whole problem was that it was written by hand. On 2026-10-14 it got a
    generator, which is the fix the rest of this module was waiting for."""
    provenance = document()["provenance"]
    assert provenance["measured_at"] == "2026-09-28", "the original measurement date is history"
    assert provenance["re_measured_at"] == "2026-10-14"
    assert provenance["has_a_generator_script"] is True
    assert len(provenance["regressors_retrained_since"]) >= 2
    script = (pathlib.Path(__file__).resolve().parents[2]
              / "tools/measure_organism_specialisation.py")
    assert script.exists(), "the file claims a generator; it has to be there"
    assert "--write" in script.read_text(encoding="utf-8")


def test_the_served_set_is_exactly_what_the_stated_rule_admits():
    """The rule and the practice have to agree, and the one exception has to be named.

    Before this was checked, three targets disagreed with the stated rule in two directions at
    once: two qualified and were withheld, one was served without qualifying. A rule that the
    served set does not follow is not the rule.
    """
    for decision in document()["decisions"]:
        measurement = decision["measurement"]
        positive = int(str(measurement["splits_positive"]).split("/")[0])
        qualifies = measurement["gain_ci95"][0] > 0 and positive >= 14
        assert bool(decision["served"]) == qualifies, decision["target"]


def test_every_served_decision_is_still_a_served_model_with_a_card():
    cards = load_predictor_model_cards()
    for decision in served_models():
        assert decision["model_name"] in cards, (
            f"{decision['target']} is served but has no model card")


def test_the_recorded_drift_matches_what_the_cards_say_now():
    """The provenance block quotes numbers, so it gets the same treatment as any other
    quoted figure: it has to agree with the artifact. A retrain that moves a model and leaves
    this file alone turns this red, which is the whole point."""
    cards = load_predictor_model_cards()
    recorded = document()["provenance"]["measured_drift_in_the_served_models"]
    assert recorded, "no drift recorded; the provenance block is not describing anything"
    for name, entry in recorded.items():
        now = (cards[name].get("metrics") or {})["spearman"]
        assert entry["rank_correlation_now"] == pytest.approx(now, abs=1e-6), (
            f"{name} now scores {now}; the file still records {entry['rank_correlation_now']}. "
            "Re-run the generator, or update the provenance block.")
        assert entry["moved"] == pytest.approx(
            entry["rank_correlation_now"] - entry["rank_correlation_when_measured"], abs=1e-4)


def test_a_drifted_gain_tells_the_researcher_which_model_it_was_measured_on():
    """The researcher-facing half. A gain presented beside a different model's rank
    correlation, with nothing saying so, is one card asserting two incompatible things."""
    cards = load_predictor_model_cards()
    annotated = 0
    for decision in served_models():
        card = cards[decision["model_name"]]
        comparison = pooled_comparison_for(card)
        was = (decision.get("measurement") or {})["rank_correlation"]
        now = (card.get("metrics") or {})["spearman"]
        if abs(now - was) > GAIN_MEASUREMENT_TOLERANCE:
            note = comparison[STALE_KEY]
            assert note["rank_correlation_when_the_gain_was_measured"] == pytest.approx(was, abs=1e-4)
            assert note["rank_correlation_of_the_model_now_serving"] == pytest.approx(now, abs=1e-4)
            annotated += 1
        else:
            assert STALE_KEY not in comparison, (
                f"{decision['target']} has not drifted but is flagged as if it had")
    assert annotated, "no served model has drifted; this test needs rewriting, not deleting"


def test_the_smallest_endpoints_declare_how_unstable_their_gain_is():
    """What replaced the drift concern, now that the gains are measured on today's models.

    The earlier version of this test asserted that the two narrowest intervals had drifted
    further than their own lower bounds -- a real concern while the file was two retrains old
    and hand-written. Re-measuring it removed the staleness and revealed the durable problem
    underneath: these endpoints are small, and the gain swings across splits far more than the
    interval suggests. K. pneumoniae has 904 rows and a per-split sd of 0.076, S. epidermidis
    1,304 rows and 0.068, against 0.019 for Gram-negative. A decision on either is made at a
    precision the data does not support, so the file has to publish the spread rather than only
    the interval.
    """
    document_decisions = {d["target"]: d for d in document()["decisions"]}
    spreads = {t: document_decisions[t]["measurement"]["per_split_sd"]
               for t in document_decisions}
    biggest = max(spreads, key=spreads.get)
    assert spreads[biggest] > 0.05, (
        f"the widest per-split sd is {biggest} at {spreads[biggest]}; if every endpoint has "
        "settled below 0.05 this test should be deleted rather than loosened")
    for target in ("klebsiella pneumoniae", "staphylococcus epidermidis"):
        measurement = document_decisions[target]["measurement"]
        assert measurement["per_split_sd"] > 0.05, target
        assert measurement["splits_positive"], target
        # The frozen partition is reported beside the varying-split gain precisely because the
        # two disagree most here: a single partition put S. epidermidis at +0.11 and the mean
        # over sixteen puts it at +0.029.
        assert "gain_on_the_frozen_partition" in measurement, target


def test_the_pooled_model_moved_too_which_is_what_makes_a_gain_unassumable():
    """A gain is a difference. Both sides of it have changed."""
    from amp.tools.model_cards import load_predictor_model_cards

    pooled = (load_predictor_model_cards()["mic_random_forest_baseline"]["metrics"] or {})
    assert isinstance(pooled.get("spearman"), (int, float))
    # The decisions file recorded pooled rank correlations of 0.3035 to 0.4612 against each
    # target's own split when the gains were measured. The pooled model's own held-out figure
    # is now well above the bottom of that range, so every recorded difference is stale on
    # both sides.
    assert pooled["spearman"] > 0.40, (
        f"pooled is at {pooled['spearman']}; if it fell back into the old range this test "
        "needs rewriting rather than deleting")


def test_a_model_whose_gain_still_describes_it_is_not_flagged():
    """So the annotation cannot become decoration on every card.

    The rank correlation is read from the decisions file rather than written in here: a literal
    was what went stale the moment the file was regenerated, which is the same failure the
    annotation itself exists to catch.
    """
    decision = next(d for d in document()["decisions"]
                    if d["target"] == "escherichia coli")
    fake = {"model_name": decision["model_name"],
            "metrics": {"spearman": decision["measurement"]["rank_correlation"]},
            "pooled_comparison": {"measured_gain_in_rank_correlation": 0.085}}
    assert STALE_KEY not in pooled_comparison_for(fake)


def test_a_model_that_has_moved_is_flagged():
    """The other half, so the check above cannot pass by the annotation never firing."""
    decision = next(d for d in document()["decisions"]
                    if d["target"] == "escherichia coli")
    moved = {"model_name": decision["model_name"],
             "metrics": {"spearman": decision["measurement"]["rank_correlation"] - 0.25},
             "pooled_comparison": {"measured_gain_in_rank_correlation": 0.085}}
    assert STALE_KEY in pooled_comparison_for(moved)


def test_a_card_with_no_pooled_comparison_is_left_alone():
    assert pooled_comparison_for({"model_name": "mic_random_forest_baseline",
                                  "metrics": {"spearman": 0.3982}}) == {}
