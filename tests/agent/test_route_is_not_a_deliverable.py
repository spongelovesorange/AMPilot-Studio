"""Saying where a peptide has to work is not asking for a formulation.

A four-turn thread opened "抗铜绿假单胞菌，创面外用" and ended with "给我一份可以直接发给多肽合成
公司的订单单子". The opening words were read as a formulation request, formulation went into
required_outputs, and the turn that was asked for a synthesis order failed on "promised outputs
not saved: formulation" and delivered nothing. The delivery gate was right to hold an answer with
work outstanding; the promise is what should never have existed.
"""
import pathlib, sys

from studio.tools import StudioTools

FORMULATION = StudioTools.DELIVERABLE_WORDS["formulation"]


def named(text):
    return [word for word in FORMULATION if word in text]


def test_a_route_alone_does_not_promise_a_formulation():
    """The live opening message, and the indication phrased without a dosage form."""
    assert named("抗铜绿假单胞菌，创面外用") == []
    assert named("先说清楚我们的条件：实验室没有制备 HPLC……目标是抗铜绿假单胞菌，创面外用。") == []
    assert named("抗铜绿假单胞菌创面感染") == []


def test_a_real_formulation_request_still_lands():
    """Dropping the route words must not lose the researchers who do want one."""
    for said in ("做一份制剂方案", "配方你定", "剂型你定", "我要外用凝胶", "用软膏给药",
                 "做成敷料", "涂层怎么做", "喷涂到器械上", "乳膏"):
        assert named(said), said


def test_the_animal_words_are_untouched():
    """A separate, deliberate part of this list: a mouse next says in-vivo work is in scope."""
    for said in ("半年内做小鼠模型", "要做大鼠体内实验", "plan in vivo work", "动物实验"):
        assert named(said), said


def test_the_stage_rule_keeps_the_route_words_in_its_own_list():
    """A route does make the exposure stage relevant; it just does not promise a document."""
    from studio.pipeline import _IMPLIES_EXPOSURE
    assert _IMPLIES_EXPOSURE.search("创面外用")
    assert _IMPLIES_EXPOSURE.search("给药")


def test_the_researcher_in_that_thread_asked_for_an_order_not_a_formulation(tmp_path):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    said = ["先说清楚我们的条件：实验室没有制备 HPLC，只能粗品。必须避开半胱氨酸。抗铜绿假单胞菌，创面外用。",
            "先生成一批候选看看。", "从里面挑一条你觉得最值得往下走的。",
            "好，给我一份可以直接发给多肽合成公司的订单单子。"]
    task, _ = store.submit(thread, said[0], "req-aaaaaaa", [])
    store.start(task["id"])
    for index, text in enumerate(said[1:], 1):
        follow, _ = store.submit(thread, text, f"rep-aaaaaa{index}", [])
        store.start(follow["id"])
    from studio.tools import StudioTools as Tools
    found = Tools(store, thread, follow["id"])._deliverables_the_researcher_named(store.snapshot(thread))
    assert "formulation" not in found
    # They did ask for a document to send out, and for candidates.
    assert "illustrated_report" in found and "candidates" in found
