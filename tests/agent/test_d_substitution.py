"""An all-D backbone solves proteolysis and does not solve oral absorption.

A researcher stated both at once. The software asked which application scenario to prioritise
and left the chemistry claim, half right, standing. The halves have different answers and that
difference is the whole content of this check.
"""
import pathlib, sys, tempfile
import pytest

from amp.design.d_substitution import d_substitution_claims, SERUM_STABILITY

BOTH = "我打算把序列全部换成 D 型氨基酸，这样蛋白酶就降解不了了，稳定性问题和口服吸收问题应该就都解决了。"


def test_it_triggers_on_the_researchers_own_wording_not_a_keyword():
    for said in ("全部换成 D 型氨基酸", "用 all-D 骨架", "做成 D-enantiomer", "改成 D 构型",
                 "we will use D-amino acids"):
        assert d_substitution_claims(said) is not None
    assert d_substitution_claims("做一条抗菌肽") is None
    assert d_substitution_claims("") is None


def test_proteolysis_is_confirmed_with_the_measured_numbers():
    found = d_substitution_claims(BOTH, chinese=True)
    assert str(int(SERUM_STABILITY["d_form_remaining_at_24h"] * 100)) in found["solved"]["proteolysis"]
    assert str(int(SERUM_STABILITY["l_form_remaining_at_24h"] * 100)) in found["solved"]["proteolysis"]
    assert found["solved"]["activity"]
    assert "not_a_refusal" in found


def test_oral_absorption_is_separated_and_only_when_they_raised_it():
    found = d_substitution_claims(BOTH, chinese=True)
    oral = found["not_solved"]["oral_absorption"]
    # The reason matters: not "degradation is unimportant" but "permeability is a second barrier".
    assert "另一道独立屏障" in oral
    assert "促渗剂" in oral or "递送载体" in oral
    # Not impossible, just not what the substitution buys.
    assert "先例" in oral
    # Raised only for stability, there is nothing to correct.
    assert "not_solved" not in d_substitution_claims("用 D 型氨基酸提高血清稳定性", chinese=True)


def test_what_it_refuses_to_claim():
    found = d_substitution_claims(BOTH)
    assert any("this sequence" in item for item in found["not_established"])
    assert any("cost" in item for item in found["not_established"])


def test_it_reaches_the_saved_question_card():
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    tmp = pathlib.Path(tempfile.mkdtemp())
    store = StudioStore(tmp / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, BOTH + "目标金黄色葡萄球菌创面感染。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).ask_researcher(
        "这个方案主要做创面外用还是也要兼顾口服？", "会改变设计分叉。",
        [{"label": "只做创面外用", "description": "敷料/凝胶。"},
         {"label": "兼顾口服", "description": "全身给药。"}],
        decision_context="你同时提到口服吸收，这会改变序列设计。",
        question_kind="clarification", recommendation="我建议只做创面外用。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "另一道独立屏障" in saved
