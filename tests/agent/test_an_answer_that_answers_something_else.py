"""A reply that answers a different question does not settle the one that was asked.

The run: 16 candidates generated and evaluated, and the card up was 这几条的生产路线走化学合成
还是重组表达？ with three options. The researcher replied

    就用这几条继续：AMP-7e86dc-013。其余的先不做。

which names a candidate and no route -- it is the candidate picker's own composer text, and
it answers the shortlist question, not the route question. One sentence, read wrong in both
directions at once:

  * the route question went to answered and the route was taken as theirs, so the turn ran
    the synthesis order form and posted 生产路线 · 化学合成 on nobody's authority;
  * the shortlist it did name was not counted, so the formulation gate went on holding a
    whole-batch review for a shortlist that existed.

Then the flow froze. The first round's design brief had approved 候选 + 评估, and that scope
went on withholding review_formulation for ten further turns while the stage tracker named
制剂方案 as the next step in every one of them and the delivery check recorded that it had no
saved result. The researcher reported the whole flow as 非常混乱不清晰.
"""
import pytest

from studio.input_needs import researcher_chose_candidates
from studio.pipeline import (a_batch_exists_and_nobody_has_chosen, a_route_nobody_chose,
                             outputs_on_the_menu, outputs_the_researcher_approved,
                             the_route_is_the_researchers, tools_for_this_turn,
                             _the_route_they_chose)

THE_REPLY = "就用这几条继续：AMP-7e86dc-013。其余的先不做。"

ROUTE_OPTIONS = [{"label": "化学合成"}, {"label": "重组表达（E. coli）"},
                 {"label": "先不定，两条都留着"}]


def route_card(response):
    return {"id": "q-route", "title": "这几条的生产路线走化学合成还是重组表达？",
            "status": "answered", "response": response,
            "payload": {"input_id": "stage:production:research_one", "options": ROUTE_OPTIONS}}


def a_run_with(response, deliverables=("candidates", "evaluation")):
    """A batch generated and evaluated, and one answered production card."""
    return {"questions": [{"status": "answered", "response": "按 16 条直接生成",
                           "payload": {"design_brief": {"deliverables": list(deliverables)}}},
                          route_card(response)],
            "research_items": [{"kind": "generation", "candidate_ids": ["AMP-7e86dc-013"]},
                               {"kind": "evaluation", "candidate_ids": ["AMP-7e86dc-013"]}],
            "messages": [{"role": "user", "text": THE_REPLY}],
            "artifacts": [], "decisions": []}


# --- The route was never theirs ------------------------------------------------------

def test_naming_a_candidate_on_the_route_card_does_not_settle_the_route():
    run = a_run_with(THE_REPLY)
    assert _the_route_they_chose(run) == ""
    assert the_route_is_the_researchers(run) is False


def test_the_two_readings_of_one_fact_cannot_disagree():
    """The defect was holding both at once: "the route is theirs" and "there is no route".

    Asserted as the relationship rather than as two values, because that is the thing that
    broke -- either predicate alone was defensible.
    """
    for response in (THE_REPLY, "化学合成", "重组表达（E. coli）", "先不定，两条都留着", ""):
        run = a_run_with(response)
        if _the_route_they_chose(run):
            assert the_route_is_the_researchers(run) is True, response


def test_the_handoff_is_repaired_rather_than_left_deciding_for_them():
    run = a_run_with(THE_REPLY)
    note = a_route_nobody_chose(run, "chemical_synthesis")
    assert note and "undecided" in note


def test_answering_the_card_with_a_route_still_settles_it():
    """The fix must not cost the ordinary path: picking an option is still picking it."""
    assert the_route_is_the_researchers(a_run_with("化学合成")) is True
    assert a_route_nobody_chose(a_run_with("化学合成"), "chemical_synthesis") is None


def test_the_option_that_leaves_it_open_is_an_answer_and_still_not_a_route():
    """先不定 is them answering, and the answer is "not yet" -- so no route may be recorded."""
    run = a_run_with("先不定，两条都留着")
    assert _the_route_they_chose(run) == ""
    assert a_route_nobody_chose(run, "chemical_synthesis")


def test_a_route_named_later_in_their_own_words_still_counts():
    """The old code returned on the first answered card, so a non-answer there stopped the
    search. A route they go on to name counts wherever they named it."""
    run = a_run_with(THE_REPLY)
    run["messages"] = run["messages"] + [{"role": "user", "text": "算了，这批就走化学合成"}]
    assert _the_route_they_chose(run) == "化学合成"
    assert the_route_is_the_researchers(run) is True


# --- The shortlist it did name was theirs --------------------------------------------

def test_the_candidate_they_named_on_the_card_is_a_shortlist():
    run = a_run_with(THE_REPLY)
    assert researcher_chose_candidates(run) == {"AMP-7e86dc-013"}
    assert a_batch_exists_and_nobody_has_chosen(run) is False


def test_the_gate_and_the_choice_predicate_agree():
    """Two ways of asking "has anyone chosen" is how they came apart. Whenever the shipped
    choice predicate finds a candidate, the formulation gate must be open."""
    for response in (THE_REPLY, "就用 AMP-7e86dc-013 继续", "先做 MIC / 杀菌", ""):
        run = a_run_with(response)
        if researcher_chose_candidates(run):
            assert a_batch_exists_and_nobody_has_chosen(run) is False, response


def test_a_batch_nobody_picked_from_still_holds_the_review():
    """The guard this gate was built for is unchanged."""
    run = a_run_with("先不定，两条都留着")
    run["messages"] = []
    assert a_batch_exists_and_nobody_has_chosen(run) is True


# --- The brief scopes its round, not the thread --------------------------------------

MENU = ["review_formulation", "prepare_candidates", "ask_researcher",
        "assemble_research_report", "design_expression_insert", "create_document"]


def test_the_formulation_tool_is_on_the_menu_once_the_approved_round_is_delivered():
    run = a_run_with(THE_REPLY)
    _, withheld = tools_for_this_turn(MENU, outputs_on_the_menu(run))
    assert "review_formulation" not in withheld


def test_the_promise_is_not_widened_with_the_permission():
    """required_outputs is forced to contain what the brief promised, and a turn fails without
    it. Widening that too would make every later turn owe a report nobody asked for."""
    run = a_run_with(THE_REPLY)
    assert outputs_the_researcher_approved(run) == {"generation", "evaluation"}
    assert outputs_the_researcher_approved(run) < outputs_on_the_menu(run)


def test_the_round_the_brief_released_cannot_widen_itself():
    """The menu is recomputed on every continuation inside a turn.

    Counting what THIS turn has just saved would let the brief's own round open the next
    stage halfway through itself: generate and evaluate on one continuation, and the next
    finds the brief delivered and offers the formulation. That is 制剂又在计算评估这一步莫名
    跑出来了, the report the scoping exists for. The trajectory invariant draws the same line
    -- work_beyond_the_round_they_approved reads only the task the brief released -- and the
    two have to agree.
    """
    run = a_run_with(THE_REPLY)
    for item in run["research_items"]:
        item["task_id"] = "task-the-brief-released"
    _, withheld = tools_for_this_turn(MENU, outputs_on_the_menu(run, "task-the-brief-released"))
    assert "review_formulation" in withheld
    # A later turn reads the same state and the round is behind it.
    _, withheld = tools_for_this_turn(MENU, outputs_on_the_menu(run, "task-a-later-one"))
    assert "review_formulation" not in withheld


def test_inside_the_round_the_scope_still_holds():
    """The scoping was added to stop a formulation appearing at the screening step, and that
    round is not delivered until its own deliverables are on file."""
    run = a_run_with(THE_REPLY, deliverables=("candidates", "evaluation", "illustrated_report"))
    _, withheld = tools_for_this_turn(MENU, outputs_on_the_menu(run))
    assert "review_formulation" in withheld


def test_a_thread_with_no_brief_is_still_unscoped():
    run = a_run_with(THE_REPLY)
    run["questions"] = [route_card(THE_REPLY)]
    assert outputs_on_the_menu(run) is None
    _, withheld = tools_for_this_turn(MENU, outputs_on_the_menu(run))
    assert withheld == []


# --- The order form is the route, so it waits for the route ---------------------------

def a_thread_with_a_batch(tmp_path, said="为烧伤创面设计一批抗菌肽"):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, said, "request-id", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "generation", "Candidate generation", "1 candidate",
                    {"candidates": [{"candidate_id": "AMP-7e86dc-013", "sequence": "KKLAPIIKGALAYKTHF"}]})
    return store, thread, task["id"], StudioTools(store, thread, task["id"])


def test_the_order_form_waits_for_the_route_not_only_for_the_candidates(tmp_path):
    """The card the researcher actually reads is emitted by this call, so gating the handoff
    field alone left the symptom in place."""
    store, thread, task, tools = a_thread_with_a_batch(tmp_path)
    store.record_decision(thread, "先用哪条", "就用 AMP-7e86dc-013 继续", "chose-013",
                          store.snapshot(thread)["thread"]["revision"])
    later, _ = store.submit(thread, "继续", "after", [])
    store.start(later["id"])
    tools = __import__("studio.tools", fromlist=["StudioTools"]).StudioTools(store, thread, later["id"])
    with pytest.raises(ValueError) as raised:
        tools.synthesis_order_form(candidate_count=1)
    assert "nobody has chosen a route" in str(raised.value)
    assert "inspect_production_options" in str(raised.value)


def test_asking_for_an_order_form_in_their_own_words_is_naming_the_route(tmp_path):
    """訂肽 is a route they named. The gate must not stop a researcher who asked for this."""
    store, thread, task, _ = a_thread_with_a_batch(tmp_path, said="帮我把这条订肽的单子做出来")
    store.record_decision(thread, "先用哪条", "就用 AMP-7e86dc-013 继续", "chose-013",
                          store.snapshot(thread)["thread"]["revision"])
    later, _ = store.submit(thread, "帮我把这条订肽的单子做出来", "after", [])
    store.start(later["id"])
    tools = __import__("studio.tools", fromlist=["StudioTools"]).StudioTools(store, thread, later["id"])
    assert tools.synthesis_order_form(candidate_count=1)


def test_the_candidate_gate_still_fires_first(tmp_path):
    """Both are owed; the one about their money is the one already reported."""
    store, thread, task, tools = a_thread_with_a_batch(tmp_path)
    with pytest.raises(ValueError) as raised:
        tools.synthesis_order_form(candidate_count=1)
    assert "waits for the researcher to choose" in str(raised.value)
