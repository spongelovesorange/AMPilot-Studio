"""What the server appends to a delivery must pass the check the model's answer passes.

The delivery receipt used to close with 下一步，请告诉我：最终制剂形态尚未定成单一方案。
暂不清楚也可以直接说“不确定”，先保留待定并比较方案。 That is the shape
asked_in_prose_instead_of_on_a_card exists to stop -- its own comment quotes this
wording and names the defect: the researcher is offered a defer option that only the
question card implements. Typing 不确定 into the composer runs nothing.

The guard never had a chance. It reads the turn's answer; this text is appended after
it, on the way out. So the invariant is not a better check but a narrower one on
ourselves: whatever the server adds must already satisfy the rule we enforce on the
model. These tests run the receipt through that guard.

The item and its wording are from the live run of 2026-09-29 that reported it.
"""
import pytest

from studio.agent import report_delivery_reply
from studio.input_needs import asked_in_prose_instead_of_on_a_card


ITEM = "最终制剂形态尚未定成单一方案"
ITEM_EN = "the final dosage form is not settled on a single option"


def snapshot(request, item, **over):
    return {"messages": [{"role": "user", "text": request}],
            "questions": [], "artifacts": [{"id": "artifact_1", "title": "鲍曼不动杆菌创面局部抗菌肽设计"}],
            "attachments": [],
            "deliveries": [{"task_id": "task_1", "delivery_kind": "illustrated_report",
                            "status": "saved", "artifact_id": "artifact_1",
                            "linked_outputs": {}, "handoff_proposal": {},
                            "handoff_summary": {"researcher_inputs": [
                                {"item": item, "owner": "researcher",
                                 "next_action": "先做最小比较再决定"}]}}],
            **over}


def test_the_receipt_passes_the_check_we_apply_to_the_model():
    """The whole point, and the only test here that would have caught the incident."""
    snap = snapshot("帮我设计一条抗菌肽", ITEM)
    reply = report_delivery_reply(snap, "task_1")
    assert ITEM in reply, "the open item still has to reach the researcher"
    assert asked_in_prose_instead_of_on_a_card(snap, reply, set(), "task_1") is None, \
        "the server appended something it would have rejected from the model"


def test_the_english_receipt_passes_it_too():
    snap = snapshot("Design a peptide for me", ITEM_EN)
    reply = report_delivery_reply(snap, "task_1")
    assert ITEM_EN in reply
    assert asked_in_prose_instead_of_on_a_card(snap, reply, set(), "task_1") is None


def test_it_does_not_offer_a_defer_that_only_the_card_implements():
    """不确定 typed into the composer records nothing against the open need; the card's
    own defer button does. Offering it in prose describes a control that is not there."""
    reply = report_delivery_reply(snapshot("帮我设计一条抗菌肽", ITEM), "task_1")
    assert "不确定" not in reply
    assert "请告诉我" not in reply


def test_it_states_the_open_item_instead_of_asking_for_it():
    reply = report_delivery_reply(snapshot("帮我设计一条抗菌肽", ITEM), "task_1")
    assert "还有一项没定" in reply and "保持待定" in reply
    assert reply.rstrip()[-1:] not in {"？", "?"}


def test_a_receipt_with_nothing_open_says_nothing_about_it():
    snap = snapshot("帮我设计一条抗菌肽", ITEM)
    snap["deliveries"][0]["handoff_summary"]["researcher_inputs"] = []
    reply = report_delivery_reply(snap, "task_1")
    assert "还有一项没定" not in reply
    assert asked_in_prose_instead_of_on_a_card(snap, reply, set(), "task_1") is None


def test_the_item_keeps_its_own_full_stop_and_gains_no_second_one():
    """A saved item usually ends in its own 。 -- appending another printed 。。"""
    reply = report_delivery_reply(snapshot("帮我设计一条抗菌肽", ITEM + "。"), "task_1")
    assert "。。" not in reply


def test_an_open_item_that_says_不确定_in_its_own_words_still_passes():
    """The guard looks for the tool offering a defer, not for the characters. A live
    open item reads 塑料基材（不确定可保留待定）-- the researcher's own uncertainty,
    quoted back. The receipt must carry it without that turning into an offer."""
    snap = snapshot("保存初稿", "塑料基材（不确定可保留待定）")
    reply = report_delivery_reply(snap, "task_1")
    assert "塑料基材（不确定可保留待定）" in reply
    assert asked_in_prose_instead_of_on_a_card(snap, reply, set(), "task_1") is None
