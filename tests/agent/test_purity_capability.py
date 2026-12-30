"""A stated lab limit whose consequence is not what the researcher thought.

A thread opened with "实验室没有制备 HPLC，所以拿到的肽只能是粗品纯度". The order form's purity
line is a fixed ">= 95 % by analytical RP-HPLC" and synthesis_order took no argument that could
have heard them, so the constraint could not reach the deliverable at all.

Adding a parameter so the form could print "crude" would have been the wrong fix. Purity is a
grade the customer selects and the vendor delivers, and the purification is the vendor's work on
the vendor's equipment -- so the limit is real and the conclusion drawn from it is not.
"""
import pathlib, sys
import pytest

from amp.bench.synthesis_order import (no_in_house_purification, purity_is_the_vendors_job,
                                      synthesis_order, PURITY_GRADES)

SAID = "实验室没有制备 HPLC，所以拿到的肽只能是粗品纯度。必须完全避开半胱氨酸。"


def test_it_hears_the_researchers_own_wording():
    assert no_in_house_purification(SAID) == "没有制备 HPLC"
    for said in ("做不了精纯", "只能拿到粗品", "we have no prep HPLC", "crude only", "无法自行纯化"):
        assert no_in_house_purification(said)
    # A lab that has the equipment says nothing that should trigger this.
    assert no_in_house_purification("我们有 HPLC 和质谱") == ""
    assert no_in_house_purification("") == ""


def test_the_purity_grade_is_kept_and_explained_rather_than_downgraded():
    """Printing "crude" because they asked would spend the experiment, not the budget."""
    spec = synthesis_order(candidate_count=3, length=20, cysteines=0, researcher_said=SAID).as_dict()
    purity = next(f for f in spec["fields"] if f["key"] == "purity")
    assert "95" in purity["value_zh"] and "95" in purity["value_en"]
    assert "纯化是合成公司做的" in purity["why_zh"]
    capability = spec["purity_capability"]
    assert capability["the_constraint_is_real"]
    assert "客户指定" in capability["the_consequence_is_not"]
    # The grades a vendor actually offers, so the correction is concrete.
    assert "crude" in PURITY_GRADES and ">= 95 %" in PURITY_GRADES


def test_it_separates_what_the_missing_equipment_does_limit():
    capability = purity_is_the_vendors_job("没有制备 HPLC", chinese=True)
    # Not a blanket "you were wrong": the real consequence is stated too.
    assert "复检" in capability["what_your_equipment_does_limit"]
    assert "CoA" in capability["what_your_equipment_does_limit"]
    # And why it matters is the field's own cost line, not a new claim.
    assert "缺失序列" in capability["why_it_matters"] or "副产物" in capability["why_it_matters"]


def test_a_lab_that_said_nothing_about_purification_gets_no_note():
    spec = synthesis_order(candidate_count=3, length=20, cysteines=0,
                           researcher_said="我们有 HPLC 和质谱").as_dict()
    assert "purity_capability" not in spec
    assert synthesis_order(candidate_count=1).as_dict().get("purity_capability") is None


def test_it_reaches_the_saved_report(tmp_path):
    """The renderer returning the right string proves nothing about the saved document."""
    from runtime.studio_store import StudioStore
    from studio.reports import _synthesis_order_section
    section = _synthesis_order_section(["AMP-test-001"], chinese=True, length=20, cysteines=0, said=SAID)
    assert "关于纯度这一栏" in section
    assert "纯化是合成公司" in section
    # And the table row still asks for 95 %, because that is what they should order.
    assert "≥ 95%" in section
    plain = _synthesis_order_section(["AMP-test-001"], chinese=True, length=20, cysteines=0,
                                     said="我们有 HPLC")
    assert "关于纯度这一栏" not in plain


def test_the_correction_meets_the_claim_where_it_is_made(tmp_path):
    """The order form was the wrong place for it.

    Over four turns the software repeated the researcher's inference back to them -- "因为实验室
    没有制备 HPLC，所以接受粗品纯度" appeared in its own plan and its own answer -- and the run ended
    before an order was ever built, so the correction living in synthesis_order never ran. A wrong
    conclusion has to be met where it is stated, not where its consequence would have surfaced.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, SAID + "目标是抗铜绿假单胞菌，创面外用。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).ask_researcher(
        "这第一单想按哪个最高测试浓度来算量？", "这决定订购毫克数。",
        [{"label": "128 µg/mL", "description": "常规上限。"},
         {"label": "256 µg/mL", "description": "留更多余量。"}],
        # The model's own sentence from the live run, carrying the researcher's inference.
        decision_context="路线切到化学合成下单：因为实验室没有制备 HPLC，所以接受粗品纯度。",
        question_kind="clarification", recommendation="我建议 128 µg/mL。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "纯度这一栏不用降" in saved
    assert "客户指定" in saved
    # The model's sentence is kept; it just no longer stands alone.
    assert "接受粗品纯度" in saved


def test_a_lab_with_equipment_gets_no_correction_on_its_card(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "我们有制备 HPLC 和质谱。抗铜绿假单胞菌，创面外用。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).ask_researcher(
        "这第一单按哪个最高测试浓度算量？", "决定订购毫克数。",
        [{"label": "128 µg/mL", "description": "常规上限。"},
         {"label": "256 µg/mL", "description": "留余量。"}],
        decision_context="路线切到化学合成下单。", question_kind="clarification",
        recommendation="我建议 128 µg/mL。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "纯度这一栏不用降" not in saved


REAL_ORDER = """# 多肽合成公司订单单子

## 请下单填写的字段
| 字段 | 订单填写内容 | 备注 |
|---|---|---|
| 纯度 | **粗品** | 按粗品路线下单 |
| 盐型 / 反离子 | **醋酸盐（acetate salt），去除 TFA** | 不要混用盐型 |
"""


def test_a_correct_tool_result_does_not_reach_a_hand_written_order(tmp_path):
    """The document is the deliverable, and nothing makes the model use the tool's answer.

    One turn called synthesis_order_form, was handed ">= 95 %（分析型 RP-HPLC）" together with the
    reason a lab without a preparative HPLC can still order it, and wrote "| 纯度 | 粗品 |" into the
    document anyway. So the check is at the save boundary, like the assay table's.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    import sqlite3
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, SAID + "抗铜绿假单胞菌，创面外用。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).create_document("多肽合成公司订单单子", REAL_ORDER)
    db = sqlite3.connect(tmp_path / "w.sqlite")
    db.row_factory = sqlite3.Row
    saved = db.execute("SELECT content FROM artifacts WHERE thread_id=?", (thread,)).fetchone()["content"]
    assert "这份单子上的纯度要改" in saved
    assert "客户指定" in saved
    # The order's other fields are untouched.
    assert "醋酸盐" in saved


def test_the_check_does_not_fire_on_its_own_correction(tmp_path):
    """The correction names the grades a vendor sells, and 粗品 is one of them."""
    from amp.bench.synthesis_order import crude_written_into_an_order, purity_is_the_vendors_job
    corrected = REAL_ORDER + purity_is_the_vendors_job("没有制备 HPLC", chinese=True)["the_consequence_is_not"]
    assert crude_written_into_an_order(corrected, SAID) is None
    # Nor on a document that merely lists what a vendor offers.
    assert crude_written_into_an_order("供应商提供粗品、脱盐、≥95% 三档", SAID) is None
    # Nor on an order that already asks for 95 %.
    assert crude_written_into_an_order("| 纯度 | ≥ 95%（分析型 RP-HPLC） | 常规等级 |", SAID) is None


def test_a_lab_that_owns_the_equipment_may_order_crude_if_it_wants(tmp_path):
    """Crude is a legitimate choice; this only corrects it when the stated reason does not hold."""
    from amp.bench.synthesis_order import crude_written_into_an_order
    assert crude_written_into_an_order(REAL_ORDER, "我们有制备 HPLC，这轮先订粗品省钱") is None
    assert crude_written_into_an_order(REAL_ORDER, "") is None


def test_both_real_documents_the_model_produced(tmp_path):
    """Two runs of the same four-turn scenario, on code that already carried the order-form
    correction, and the model wrote a different purity each time: "粗品" in one and
    "≥ 95%（分析型 RP-HPLC）" with the reason in the next. The inconsistency is the argument for
    a check at the save boundary, so it is held against both real documents rather than a
    fixture written to pass.
    """
    from amp.bench.synthesis_order import crude_written_into_an_order
    here = pathlib.Path(__file__).resolve().parents[1] / "fixtures"
    wrong = (here / "order_with_crude_purity.md").read_text()
    right = (here / "order_with_correct_purity.md").read_text()
    found = crude_written_into_an_order(wrong, SAID)
    assert found and found["grade_to_order"] == ">= 95 %"
    # The run that used the tool's answer must not be second-guessed.
    assert crude_written_into_an_order(right, SAID) is None


def test_the_correction_is_written_once_in_either_language():
    """The repeat sentinel was a Chinese substring, so English orders got it every save.

    crude_written_into_an_order appends the correction to the document it is given, and
    skips when the document already carries it. The marker it looked for was 纯化是合成公司 --
    Chinese only -- while the block it writes is in whichever language the order is in. An
    English order therefore never looked corrected: saving it three times appended the same
    1123-character warning three times, each telling the researcher again that the purity
    line is wrong. The Chinese path stopped after one, which is what made it look guarded.
    """
    from amp.bench.synthesis_order import crude_written_into_an_order

    def saves(document, said, chinese):
        """How many times the correction gets appended over three saves."""
        appended = 0
        for _ in range(3):
            found = crude_written_into_an_order(document, said, chinese=chinese)
            if found is None:
                break
            document += found["notice"]
            appended += 1
        return appended, document

    english, document = saves("## Synthesis order\n\n| Purity | crude |\n",
                              "We have no HPLC here, so no in-house purification.", False)
    assert english == 1, "an English order is corrected once, not once per save"
    assert document.count("purity line on this order is wrong") == 1

    chinese, _ = saves("## 合成订购单\n\n| 纯度 | 粗品 |\n",
                       "我们这儿没有制备 HPLC，不做自己纯化", True)
    assert chinese == 1

    # A document written in one language and re-saved under the other is not corrected twice.
    mixed = "## Synthesis order\n\n| Purity | crude |\n"
    first = crude_written_into_an_order(mixed, "We have no HPLC, no in-house purification.", chinese=False)
    assert first is not None
    assert crude_written_into_an_order(mixed + first["notice"],
                                      "我们没有制备 HPLC，不做自己纯化", chinese=True) is None
