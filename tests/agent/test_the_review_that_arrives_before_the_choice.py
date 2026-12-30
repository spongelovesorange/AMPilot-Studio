"""A whole-batch formulation review, landing in the turn that generated the batch.

Reported twice by the same researcher: 制剂方案也不知道放在哪儿了 就放在生成的那一步了,
then 制剂又在计算评估这一步莫名跑出来了. Both times the review had run over all sixteen
candidates inside the generation turn, under a question asking which three to carry
forward -- so it reads as the formulation plan for candidates nobody has picked.

Running it there is deliberate and stays: it informs the choice. What was missing is
that the card never said which of the two it was. The pipeline already draws the line --
the use environment counts from this review, the formulation plan waits for a shortlist
-- and the card is where the researcher meets it first.

Whether a shortlist exists is a fact about the thread, so it is read from the store when
the card is emitted, never asked of the reviewer.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.milestones import formulation
from studio.tools import StudioTools


REVIEW = {"id": "research_" + "f" * 20, "title": "Formulation review · burn wound",
          "evidence_counting": {"publication_views": 598},
          "assessments": [{"candidate_id": f"AMP-20a1dd-{n:03d}", "recommendation_level": "review",
                           "uncertainty": "high"} for n in range(1, 17)]}


def test_a_review_before_any_choice_says_so_on_the_card():
    card = formulation(REVIEW, before_any_shortlist=True)
    assert card["before_any_shortlist"] is True
    assert card["candidate_reviews"] == 16


def test_a_review_after_the_shortlist_carries_no_such_note():
    assert formulation(REVIEW, before_any_shortlist=False)["before_any_shortlist"] is False
    assert formulation(REVIEW)["before_any_shortlist"] is False, 'the default is the quiet one'


def test_the_flag_is_read_from_the_thread_not_from_the_review(tmp_path):
    """The tool that wrote the review has no opinion about whether anyone has chosen."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    assert tools._a_shortlist_is_on_the_record() is False

    # The form the card's own options take, and what a recorded answer to them looks like.
    store.save_artifact(thread, "比较稿", "纳入比较：AMP-20a1dd-003、010、011。", task_id=task["id"])
    assert tools._a_shortlist_is_on_the_record() is True


def test_the_review_itself_is_unchanged_either_way():
    """Only the label moves. A researcher who scrolls back to a pre-shortlist review still
    has every assessment it made."""
    before = formulation(REVIEW, before_any_shortlist=True)
    after = formulation(REVIEW, before_any_shortlist=False)
    assert before["assessments"] == after["assessments"]
    assert before["publication_views"] == after["publication_views"] == 598


def emitted_formulation_card(store, thread):
    cards = [e["data"] for e in store.events(thread, kind="research.milestone")]
    return next((c for c in cards if c.get("kind") == "formulation"), None)


def test_the_card_the_conversation_actually_receives_carries_it(tmp_path):
    """_publish_milestone is where the fact is read and attached. Testing the builder
    alone left that wiring unasserted, and a mutation that always claimed a shortlist
    existed passed every test."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    # The flag means a whole-batch review made before the shortlist, so there has to be a
    # batch. Without one the review is about the use environment and is not blocked.
    store.save_item(thread, task["id"], "generation", "Candidate generation", "16 candidates",
                    {"batch_id": "20a1dd", "returned_count": 16})

    tools._publish_milestone("review_formulation", {}, REVIEW)
    card = emitted_formulation_card(store, thread)
    assert card and card["before_any_shortlist"] is True, 'nobody had chosen yet'

    store.save_artifact(thread, "比较稿", "纳入比较：AMP-20a1dd-003、010、011。", task_id=task["id"])
    tools._publish_milestone("review_formulation", {}, {**REVIEW, "id": "research_" + "e" * 20})
    after = [e["data"] for e in store.events(thread, kind="research.milestone")
             if e["data"].get("kind") == "formulation"][-1]
    assert after["before_any_shortlist"] is False, 'the shortlist is on the record now'


# --- The route it took into that turn -------------------------------------------------
#
# Labelling the card was not enough: 还是在生成筛选这一步出来制剂了啊. The choice gate was
# already there and had an explicit carve-out -- "A formulation or matrix review that
# names no candidate does not wait" -- so naming none skipped it, and that is how a
# sixteen-candidate review kept landing in the turn that made the batch.


def batch(store, thread, task):
    store.save_item(thread, task, "generation", "Candidate generation", "16 candidates",
                    {"batch_id": "20a1dd", "returned_count": 16})


def workspace(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    return store, thread, task["id"], StudioTools(store, thread, task["id"])


def test_a_whole_batch_review_waits_for_the_shortlist(tmp_path):
    store, thread, task, tools = workspace(tmp_path)
    batch(store, thread, task)
    with pytest.raises(ValueError, match="waits for the researcher to choose"):
        tools.review_formulation(query="Compare carriers for a burn wound",
                                 application_context="topical burn wound")


def test_the_refusal_says_what_to_do_instead(tmp_path):
    """A refusal is worth its round-trip only when it changes what the researcher gets.

    This assertion used to read `"candidate IDs in the options" in ...`, which is the
    instruction `ask_researcher` REJECTS: options takes three entries of seventy
    characters, and a live run with four candidates per route burned six refusals
    against maxItems and maxLength before giving up. The test was holding the message
    to the broken wording. It now checks that the refusal carries the real limits, so
    the next call can actually be made.
    """
    from studio.tools import ask_researcher_spec_options_limits

    store, thread, task, tools = workspace(tmp_path)
    batch(store, thread, task)
    maximum_options, maximum_label = ask_researcher_spec_options_limits()
    with pytest.raises(ValueError) as raised:
        tools.review_formulation(query="Compare carriers", application_context="topical burn wound")
    said = str(raised.value)
    assert "ask_researcher" in said
    assert str(maximum_options) in said and str(maximum_label) in said
    assert "candidate IDs in the options" not in said


def test_a_review_with_no_batch_behind_it_still_runs(tmp_path):
    """Asking what carriers this use environment calls for needs no peptide, and the
    use-environment stage reads from exactly this review. Blocking it would take the
    stage with it."""
    store, thread, task, tools = workspace(tmp_path)
    try:
        tools.review_formulation(query="What do wound dressings do to a cationic peptide?",
                                 application_context="topical burn wound")
    except ValueError as error:
        assert "waits for the researcher to choose" not in str(error), 'a literature review is not gated'


def test_once_the_shortlist_is_recorded_it_runs(tmp_path):
    store, thread, task, tools = workspace(tmp_path)
    batch(store, thread, task)
    store.save_artifact(thread, "比较稿", "纳入比较：AMP-20a1dd-003、010、011。", task_id=task)
    assert tools._a_batch_exists_and_nobody_has_chosen() is False
    try:
        tools.review_formulation(query="Compare carriers", application_context="topical burn wound")
    except ValueError as error:
        assert "waits for the researcher to choose" not in str(error)


# --- What the gate must not cost ------------------------------------------------------
#
# Holding the review back made the plan's own promise unkeepable. A live run on production
# lost a turn to it: the researcher asked for three selectivity gates, got all three, and
# the turn was failed with "promised outputs not saved: formulation" -- for an output the
# software was refusing to produce until they chose. A gate that fails the turn it is
# protecting is worse than the thing it prevents.

from studio.agent import missing_declared_outputs
from studio.pipeline import a_batch_exists_and_nobody_has_chosen


def declared(outputs, task="task_1", **over):
    return {"plan": {"delivery_task_id": task, "required_outputs": outputs},
            "research_items": [{"kind": "generation", "task_id": task}],
            "deliveries": [], "attachments": [], "messages": [], "map_views": [], **over}


def test_a_formulation_the_tool_is_holding_back_is_not_a_missing_output():
    snapshot = declared(["generation", "formulation"])
    assert a_batch_exists_and_nobody_has_chosen(snapshot) is True
    assert missing_declared_outputs(snapshot) == [], 'the turn was failed for this'


def test_once_they_have_chosen_a_missing_formulation_counts_again():
    """The gate is why it was deferred. With the gate open, an unproduced formulation is
    exactly what this check is for."""
    snapshot = declared(["generation", "formulation"],
                        artifacts=[{"id": "a1", "content": "纳入比较：AMP-001、002。",
                                    "version": 1, "stale": 0,
                                    "review": {"status": "ok"}}])
    assert a_batch_exists_and_nobody_has_chosen(snapshot) is False
    assert missing_declared_outputs(snapshot) == ["formulation"]


def test_nothing_else_is_excused_by_the_gate():
    """Only the output the gate actually holds. A promised report is still missing."""
    snapshot = declared(["formulation", "illustrated_report"])
    assert missing_declared_outputs(snapshot) == ["illustrated_report"]


def test_with_no_batch_a_declared_formulation_is_still_owed():
    snapshot = declared(["formulation"], research_items=[])
    assert a_batch_exists_and_nobody_has_chosen(snapshot) is False
    assert missing_declared_outputs(snapshot) == ["formulation"]
