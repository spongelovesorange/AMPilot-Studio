"""The shortlist is the researcher's decision, so the run owns a question for it.

Screening had a card and production had a card. The shortlist -- which this repository
elsewhere calls the one decision that costs the researcher money and weeks -- had none, so it
was left to the model to ask if it thought of it. A researcher picked AMP-7e86dc-013 out of
the candidate table while the production-route card was the only thing open, and their choice
went in as the answer to THAT question: the route was read as settled and they were defaulted
into 化学合成, while the shortlist they had actually made was recorded nowhere and the
formulation went on waiting for it.

Three things had to change and this is the third. The route predicate stopped reading
"answered" as "chosen"; the candidate table stopped treating any open card as the channel for
a shortlist; and the shortlist got a card of its own for the answer to land on.
"""
from studio.input_needs import researcher_chose_candidates
from studio.next_step import THE_STAGES_THAT_ASK, shortlist_question
from studio.pipeline import a_batch_exists_and_nobody_has_chosen

SEQUENCES = ["KLTGAGKGIPKVASALK", "SLFSDVKKKLADAAKKSAPG", "QIIDGMSKIGSKFTEI",
             "DINAKKLAKKRGSKSLA", "DVMKSIRAAVKTVLKR", "FIGLFGYKEKRKSKKG"]


def a_batch(n=6):
    """An evaluation the way one is saved: summary rows plus per-candidate predictions.

    Built at the real shape rather than at the card's convenience, because what the card is
    allowed to say depends on what an evaluation actually holds -- and a fixture that invents
    fields would let the card invent them too.
    """
    rows, candidates = [], []
    for i, sequence in enumerate(SEQUENCES[:n], start=1):
        cid = "AMP-06a911-%03d" % i
        rows.append({"candidate_id": cid, "length": len(sequence),
                     "charge": 3.0 + i * 0.4, "charge_ph": 7.4})
        candidates.append({"candidate_id": cid, "sequence": sequence, "predictions": [
            {"task": "MIC", "prediction_type": "regression", "value": 12.0,
             "model_name": "mic_baseline", "held_out_rank_correlation": 0.42},
            {"task": "HC50 hemolysis", "prediction_type": "regression",
             "value": {"hc50_uM": 12.0 * (2 + i)},
             "model_name": "hc50_external", "held_out_rank_correlation": 0.41},
        ]})
    return {"research_items": [{"id": "research_eval", "kind": "evaluation",
                                "payload": {"summary": rows, "candidates": candidates}}],
            "questions": [], "messages": [], "decisions": [], "artifacts": []}


def card(snapshot):
    return shortlist_question(snapshot, chinese=True)


def test_the_shortlist_stage_now_carries_a_question():
    assert "shortlist" in THE_STAGES_THAT_ASK
    assert card(a_batch()) is not None


def test_the_card_names_the_candidates_so_the_answer_records_which_ones():
    """A label the researcher clicks has to come back as a shortlist. Options that describe a
    choice without naming it are how a pick became prose in the first place."""
    question = card(a_batch())
    described = " ".join(option["description"] for option in question["options"])
    assert "AMP-06a911-" in described


def test_answering_it_records_the_shortlist_and_opens_the_formulation():
    """The loop that matters: the card's own label, read back by the shipped predicate."""
    snapshot = a_batch()
    question = card(snapshot)
    picked = question["options"][0]
    answered = {**snapshot, "questions": [{"id": "q", "status": "answered",
                                           "response": picked["label"],
                                           "payload": {"input_id": "stage:shortlist:research_eval",
                                                       "options": question["options"]}}]}
    chosen = researcher_chose_candidates(answered)
    assert chosen, "the card's own option did not read back as a choice"
    assert all(cid.startswith("AMP-06a911-") for cid in chosen)
    snapshot_with_batch = {**answered,
                           "research_items": answered["research_items"] + [{"kind": "generation"}]}
    assert a_batch_exists_and_nobody_has_chosen(snapshot_with_batch) is False


def test_declining_to_narrow_is_not_a_shortlist():
    """Keeping the whole batch is a real answer and it is not a choice of candidates. The
    formulation keeps waiting, which is what it should do."""
    snapshot = a_batch()
    question = card(snapshot)
    keep_all = question["options"][-1]
    answered = {**snapshot,
                "research_items": snapshot["research_items"] + [{"kind": "generation"}],
                "questions": [{"id": "q", "status": "answered", "response": keep_all["label"],
                               "payload": {"input_id": "stage:shortlist:research_eval",
                                           "options": question["options"]}}]}
    assert not researcher_chose_candidates(answered)
    assert a_batch_exists_and_nobody_has_chosen(answered) is True


def test_a_settled_shortlist_is_not_asked_again():
    """Settled is settled, the same way the route question stands down. A researcher got the
    route card twice and said 什么鬼."""
    snapshot = a_batch()
    snapshot["decisions"] = [{"title": "先做哪几条", "payload": {"answer": "就用 AMP-06a911-001 继续"}}]
    assert card(snapshot) is None


def test_it_says_what_the_ordering_is_and_what_it_is_not():
    """The ordering is the selectivity index, and the repository is emphatic that it orders a
    batch rather than establishing low hemolysis. A card that ranked candidates without saying
    so would be the software asserting a safety result it does not have."""
    question = card(a_batch())
    said = question["recommendation"] + " ".join(o["description"] for o in question["options"])
    assert "选择性" in said
    assert "实测" in said or "不是低溶血" in said


def test_a_batch_too_small_to_narrow_is_not_asked_about():
    assert card(a_batch(n=1)) is None


def test_no_evaluation_means_no_card():
    assert shortlist_question({"research_items": [], "questions": [], "messages": [],
                               "decisions": [], "artifacts": []}, chinese=True) is None
