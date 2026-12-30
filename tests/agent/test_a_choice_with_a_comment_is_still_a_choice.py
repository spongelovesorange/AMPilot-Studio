"""Picking an option and typing a word in the card's own box is still picking the option.

Reproduced by driving the interface on 2026-12-23. The card offered three candidate
groupings and, under them, a box labelled "Add context or a change (optional)" with the
line "Your choice and any added context will be sent together." The researcher picked
"Carry forward 011 + 004 + 014" and typed "Keep the experiment plan in scope as well".

The stored reply is the label, a blank line, then the comment -- which is what the card
says it does. Two of the three readers of "which option did they pick" compared the WHOLE
reply to the label, so the comment made the choice vanish:

  * `researcher_chose_candidates` reads the candidate IDs out of the picked option's
    description. No match, no IDs, so the shortlist gate refused the formulation review as
    "waiting for the researcher to choose from the batch" -- to the researcher who had
    just chosen -- and the shortlist stage stayed open with nothing that could close it.
  * `_the_answer_is_one_of_its_options` read the same reply as "not an answer to this card
    at all", which is what decides whether a production card was answered.

The store had it right all along, which is how one fact came to be read three ways.
"""
from __future__ import annotations

import pytest

from studio.input_needs import _batch_ids, researcher_chose_candidates, the_option_they_picked
from studio.pipeline import _the_answer_is_one_of_its_options


LABEL = "Carry forward 011 + 004 + 014"
COMMENT = ("Keep the experiment plan in scope as well; it was part of the brief I approved. "
           "Please continue through formulation, production and the bench handoff.")
OPTIONS = [
    {"label": LABEL,
     "description": ("Carry AMP-0e9836-011, AMP-0e9836-004 and AMP-0e9836-014 into the "
                     "candidate-specific handoff as a length/composition contrast panel.")},
    {"label": "Carry forward 011 only", "description": "Carry only AMP-0e9836-011 forward."},
    {"label": "Keep the whole batch for now", "description": "Retain all 16 for now."},
]


def snapshot(response):
    return {"decisions": [], "candidate_dispositions": [], "messages": [],
            "research_items": [{"kind": "evaluation"}, {"kind": "generation", "payload": {
                "candidates": [{"candidate_id": f"AMP-0e9836-{n:03d}"} for n in range(1, 17)]}}],
            "questions": [{"status": "answered", "response": response,
                           "payload": {"options": OPTIONS}}]}


# The reply exactly as the interface stored it, then the same choice with no comment, and
# with a comment joined by a single space rather than a blank line.
@pytest.mark.parametrize("response", [
    LABEL + "\n\n" + COMMENT,
    LABEL,
    LABEL + " " + COMMENT,
])
def test_the_three_candidates_are_read_from_the_picked_option(response):
    assert researcher_chose_candidates(snapshot(response)) == {
        "AMP-0e9836-011", "AMP-0e9836-004", "AMP-0e9836-014"}
    assert _the_answer_is_one_of_its_options({"options": OPTIONS}, response), (
        "and the same reply is an answer to this card, which is the other reader of this fact")


def test_a_reply_that_picked_nothing_still_picks_nothing():
    """The distinction this guards: typing while a card is up is not answering it."""
    typed = "Actually, what does haemolysis mean here?"
    assert the_option_they_picked({"options": OPTIONS}, typed) is None
    assert not _the_answer_is_one_of_its_options({"options": OPTIONS}, typed)
    assert researcher_chose_candidates(snapshot(typed)) == set()


def test_a_label_that_opens_another_cannot_claim_its_answer():
    """Longest match wins, or 'Keep the batch' would answer for 'Keep the batch for now'."""
    options = [{"label": "Keep the batch", "description": "Holds AMP-0e9836-001."},
               {"label": "Keep the batch for now", "description": "Holds AMP-0e9836-002."}]
    picked = the_option_they_picked({"options": options}, "Keep the batch for now\n\nfine by me")
    assert picked["description"] == "Holds AMP-0e9836-002."


def test_the_gate_opens_for_the_researcher_who_just_chose(tmp_path):
    """The consequence, at the call site that refused it: a formulation review on the three."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design an AMP for milk spoilage", "request-id", [])
    store.start(task["id"])
    kit = StudioTools(store, thread, task["id"])

    store.save_item(thread, task["id"], "generation", "Batch", "body", {
        "candidates": [{"candidate_id": f"AMP-0e9836-{n:03d}"} for n in range(1, 17)]}, None, None)
    store.save_item(thread, task["id"], "evaluation", "Evaluation", "body", {}, None, None)
    question = store.ask_question(thread, task["id"], "Which candidates should go forward?",
                                  "It decides which peptides get synthesised.", OPTIONS)
    store.submit(thread, LABEL + "\n\n" + COMMENT, "reply-id", [], question["id"])

    kit._needs_the_researchers_choice(
        ["AMP-0e9836-011", "AMP-0e9836-004", "AMP-0e9836-014"], "A formulation review")


# The other direction, found by driving the interface right after the fix above made this
# card's reply match at all: a BRIEF card is not a candidate card, and its numbers are counts.
BRIEF_OPTIONS = [
    {"label": "Proceed with the proposed brief",
     "description": ("Generate and evaluate the 16-candidate batch as proposed, then continue the "
                     "formulation, production and assay work toward the full report.")},
    {"label": "Revise the brief before generation",
     "description": "Specify a different spoilage organism, sequence requirement or batch size."},
]


def test_approving_a_sixteen_candidate_brief_chooses_no_candidate():
    """The live regression: "the 16-candidate batch" resolved to AMP-fab578-016.

    The shortlist stage closed on it and the overview told the researcher "you chose which
    candidates continue" -- before they had been shown a single candidate. Two things had to
    miss for that: the count guard did not know a HYPHEN can separate a number from its noun,
    and a short form was resolved from a card that is not about candidates at all.
    """
    reply = "Proceed with the proposed brief\n\nGo ahead. Please keep the illustrated report in scope."
    snap = snapshot(reply)
    snap["questions"][0]["payload"] = {"options": BRIEF_OPTIONS}
    # The batch really is on the thread by the time this answer is re-read -- the same turn
    # that approved the brief generated it -- so 016 is there to be resolved onto.
    snap["research_items"][0]["candidate_ids"] = [f"AMP-fab578-{n:03d}" for n in range(1, 17)]
    assert "AMP-fab578-016" in _batch_ids(snap), "or this test would pass on an empty batch"

    assert researcher_chose_candidates(snap) == set()
    assert the_option_they_picked({"options": BRIEF_OPTIONS}, reply)["label"] == "Proceed with the proposed brief", (
        "the brief is still answered -- it is the candidate reading that stops, not the card")


def test_a_card_whose_labels_carry_the_numbers_still_resolves_them():
    """The shape that has no full ID anywhere, recorded from a live run: "B 012 + 001 + 016"."""
    options = [{"label": "A 012 + 001 + 016 + 013", "description": "信息量更高。"},
               {"label": "B 012 + 001 + 016", "description": "最省的一组。"}]
    snap = snapshot("B 012 + 001 + 016")
    snap["questions"][0]["payload"] = {"options": options}
    # The batch short forms resolve against is the evaluation item's candidate_ids.
    snap["research_items"][0]["candidate_ids"] = [f"AMP-0e9836-{n:03d}" for n in range(1, 17)]

    assert researcher_chose_candidates(snap) == {
        "AMP-0e9836-012", "AMP-0e9836-001", "AMP-0e9836-016"}


def test_a_candidate_they_rejected_in_the_same_sentence_is_not_chosen():
    """One typed reply carries both halves, and only the card's options were read that way.

    A researcher who writes 就用 005 和 011 继续，不要 013，它溶血太高 had 013 recorded as a
    candidate they chose, because the typed response was scanned for every ID in it while an
    option's description was narrowed clause by clause first. This is the decision the
    function exists to keep theirs: which peptides get synthesised.
    """
    batch = ["AMP-fab578-005", "AMP-fab578-011", "AMP-fab578-013"]

    def answered(response):
        return {"decisions": [],
                "questions": [{"status": "answered", "response": response, "payload": {}}],
                "research_items": [{"kind": "evaluation", "candidate_ids": batch}]}

    for reply in ("就用 AMP-fab578-005 和 AMP-fab578-011 继续，不要 AMP-fab578-013，它溶血太高",
                  "Take AMP-fab578-005 and AMP-fab578-011 forward, but not AMP-fab578-013.",
                  "Drop AMP-fab578-013; keep the other two: AMP-fab578-005, AMP-fab578-011."):
        assert researcher_chose_candidates(answered(reply)) == {"AMP-fab578-005", "AMP-fab578-011"}, reply


def test_a_reply_that_only_rejects_chooses_nothing():
    """Under-reading is the safe direction. A candidate wrongly left out is one they name
    again; a candidate wrongly carried forward is one they pay to make."""
    snapshot = {"decisions": [],
                "questions": [{"status": "answered", "response": "不要 AMP-fab578-013", "payload": {}}],
                "research_items": [{"kind": "evaluation", "candidate_ids": ["AMP-fab578-013"]}]}
    assert researcher_chose_candidates(snapshot) == set()


def test_a_plain_reply_still_takes_every_id_it_names():
    snapshot = {"decisions": [],
                "questions": [{"status": "answered", "payload": {},
                               "response": "Take all three: AMP-fab578-005, AMP-fab578-011, AMP-fab578-013."}],
                "research_items": [{"kind": "evaluation", "candidate_ids":
                                    ["AMP-fab578-005", "AMP-fab578-011", "AMP-fab578-013"]}]}
    assert len(researcher_chose_candidates(snapshot)) == 3
