"""The route was chosen, the construct was built, and the card came back. 什么鬼.

A live run asked 这条你要先按哪条生产路线推进？, the researcher answered 重组表达优先, and the
turn designed the insert, drew the plasmid map and finalised the handoff document. Then it
asked the same question again -- reworded with the options spelled out, under a card
explaining that 重组表达才需要把标签/融合/切割和背骨一起画出来, with the map already on screen.

ask_researcher has caught a reworded menu since a researcher typed 不太清楚，你觉得呢 and got
the same three options back in a different sentence. But it exempts a menu the researcher
answered, deliberately: 先下调疏水性 is chosen, the batch comes back short, and which knob to
turn next is a real follow-up, not repetition.

A production route is not that. It is settled once for a set of candidates and then built
against, and the run knows when it is.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools

ROUTE_MENU = [{"label": "化学合成优先", "description": "最快拿到首批样品。"},
              {"label": "重组表达优先", "description": "同步做质粒构建图。"},
              {"label": "先保留两条路线", "description": "构建图与合成分开。"}]


def workspace(tmp_path, said=()):
    """Their words go in the opening message: a second submit supersedes the running task,
    and every tool call after that is refused with "Task stopped"."""
    store = StudioStore(tmp_path / "settled.sqlite")
    thread = store.create_thread()["id"]
    opening = " ".join(["设计一批打铜绿假单胞菌的抗菌肽。", *said])
    task, _ = store.submit(thread, opening, "client-abcdefgh", [])
    store.start(task["id"])
    return store, thread, StudioTools(store, thread, task["id"])


def route_settled(tools, thread, labels=None, input_id="production_route_choice"):
    return tools._a_route_menu_already_settled(
        tools.store.snapshot(thread),
        {option["label"] for option in (labels or ROUTE_MENU)} if isinstance(labels or ROUTE_MENU, list)
        else labels, input_id)


def test_the_menu_that_came_back_is_recognised_as_settled(tmp_path):
    store, thread, tools = workspace(tmp_path, said=["重组表达优先"])
    assert route_settled(tools, thread) == "重组表达"


def test_the_runs_own_card_is_always_allowed(tmp_path):
    """A second batch with different chemistry needs its own route, and the step raises that
    question itself. Blocking the run's own id would close the only way to ask it again."""
    store, thread, tools = workspace(tmp_path, said=["重组表达优先"])
    assert route_settled(tools, thread, input_id="stage:production:research_second") == ""


def test_a_menu_about_something_else_is_untouched(tmp_path):
    """Two shared labels is the general rule and it stays general. This only names routes."""
    store, thread, tools = workspace(tmp_path, said=["重组表达优先"])
    assert route_settled(tools, thread, labels={"先做可释放水凝胶", "先做表面接枝"}) == ""


def test_a_route_nobody_has_chosen_is_still_askable(tmp_path):
    store, thread, tools = workspace(tmp_path)
    assert route_settled(tools, thread) == ""


def test_one_route_among_unrelated_options_is_not_a_route_menu(tmp_path):
    """Two of them, because a single mention is a description and not a choice between."""
    store, thread, tools = workspace(tmp_path, said=["重组表达优先"])
    assert route_settled(tools, thread, labels={"化学合成优先", "先看体外结果"}) == ""


def test_the_refusal_names_what_they_chose_and_how_to_ask_again(tmp_path):
    """A refusal the model cannot act on costs a round-trip and changes nothing."""
    store, thread, tools = workspace(tmp_path, said=["重组表达优先"])
    with pytest.raises(ValueError) as refused:
        tools.call("ask_researcher", {
            "question": "AMP-x-001 这条你要先按哪条生产路线推进：化学合成，还是重组表达？",
            "why_it_matters": "化学合成不需要质粒构建图。",
            "options": ROUTE_MENU, "question_kind": "decision",
            "recommendation": "重组表达优先：构建图已经在手上了。",
            "input_id": "production_route_choice",
            "decision_context": "构建图已经画好了。"})
    message = str(refused.value)
    assert "重组表达" in message
    assert "already settled" in message
    assert "stage:production" in message or "input_id" in message


def test_the_menu_that_recurs_is_still_allowed(tmp_path):
    """The exemption this narrows. 先下调疏水性 is answered, the batch comes back short, and
    which knob to turn next is the work continuing -- a run was blocked from that three times
    before the exemption existed, and it stays."""
    store, thread, tools = workspace(tmp_path, said=["先下调疏水性"])
    assert route_settled(tools, thread, labels={"先下调疏水性", "先提净电荷"}) == ""
