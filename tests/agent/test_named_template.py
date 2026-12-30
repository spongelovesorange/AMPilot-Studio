"""Naming an existing drug as the template is a checkable claim about what that drug does.

A thread proposed borrowing daptomycin's calcium-dependent depolarisation for Acinetobacter
baumannii. The software asked which application scenario to prioritise, in twenty seconds, with
no retrieval at all, and never said that daptomycin is inactive against Gram-negatives because
the outer membrane keeps it away from the membrane it depolarises. Its own curated record says
the indications are Gram-positive.
"""
import json, pathlib, sys, tempfile
import pytest

from amp.datahub.curated_library import get_library
from amp.design.drug_named import drugs_named, template_against_the_target, MINIMUM_NAME_LENGTH

library = get_library()
pytestmark = pytest.mark.skipif(library is None, reason="curated clinical library not installed")
DAPTO = "达托霉素这种环脂肽的机制很漂亮——钙依赖插膜、去极化。我想照它的思路做一条打鲍曼不动杆菌的环脂肽。"


def test_generic_peptide_requests_do_not_name_a_drug_template():
    text = "Help me design an antimicrobial peptide packaging film. Do not generate candidates yet."
    assert drugs_named(text, library) == []
    assert template_against_the_target(text, text, library) is None
    assert drugs_named("Compare antimicrobial peptides against Candida albicans.", library) == []
    assert drugs_named("Complete the final illustrated research report for the cheese film.", library) == []


def test_a_chinese_drug_name_reaches_an_english_only_catalogue():
    assert [d["matched_name"] for d in drugs_named(DAPTO, library)] == ["daptomycin"]
    # The catalogue's name is "colistimethate sodium"; nobody writes it that way.
    matched = " ".join(d["matched_name"] for d in drugs_named("参考黏菌素的做法", library))
    assert "colistimethate" in matched
    assert "polymyxin" in " ".join(d["matched_name"] for d in drugs_named("copy polymyxin", library))


def test_the_mismatch_names_the_barrier_rather_than_refusing():
    found = template_against_the_target(DAPTO, "鲍曼不动杆菌", library, chinese=True)
    assert found["target_classes"] == ["gram_negative"]
    assert found["drugs"][0]["covers"] == ["gram_positive"]
    assert "外膜" in found["the_barrier"]
    assert "not_a_refusal" in found
    assert "before asking anything else" in found["required_next_action"]


def test_a_template_that_matches_the_target_is_silent():
    """Colistin for Acinetobacter is the right template, not a mismatch."""
    assert template_against_the_target("参考黏菌素做鲍曼不动杆菌", "鲍曼不动杆菌", library) is None
    assert template_against_the_target("照达托霉素做金黄色葡萄球菌", "金黄色葡萄球菌", library) is None
    assert template_against_the_target("做一条打鲍曼不动杆菌的肽", "鲍曼不动杆菌", library) is None
    assert template_against_the_target("", "", library) is None


def test_short_names_do_not_match_inside_ordinary_words():
    assert MINIMUM_NAME_LENGTH >= 5
    # A two or three letter code would otherwise match inside unrelated text.
    for row in drugs_named("we plan a P-113 comparison and an OMN-6 control", library):
        assert len(row["matched_name"]) >= MINIMUM_NAME_LENGTH


def test_it_reaches_the_saved_question_card():
    """A module returning the right dict proves nothing about what the researcher sees."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    tmp = pathlib.Path(tempfile.mkdtemp())
    store = StudioStore(tmp / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DAPTO + "帮我规划一下。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).ask_researcher(
        "这条环脂肽先按哪个场景优先？", "场景会改变设计分叉。",
        [{"label": "创面外用", "description": "敷料/凝胶。"},
         {"label": "肺部吸入", "description": "雾化。"}],
        decision_context="后续设计会因场景不同而明显分叉。", question_kind="clarification",
        recommendation="我建议先做创面外用。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "先说这一条" in saved
    assert "daptomycin" in saved and "革兰阳性菌" in saved
    assert "外膜" in saved


def test_the_finding_survives_a_preamble_that_gets_dropped():
    """The exact live failure: a preamble echoing two option labels is blanked by design, and an
    appended finding placed before that rule went with it. The card saved decision_context "" and
    every unit test passed, because the function had returned the right string.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    tmp = pathlib.Path(tempfile.mkdtemp())
    store = StudioStore(tmp / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DAPTO + "帮我规划一下。", "req-aaaaaaa", [])
    store.start(task["id"])
    StudioTools(store, thread, task["id"]).ask_researcher(
        "这条环脂肽你先按哪个场景来规划？", "场景一变，后续优化重点就变。",
        [{"label": "体外筛选", "description": "先做机制清楚的先导。"},
         {"label": "局部用药", "description": "皮肤/创面/器械表面。"},
         {"label": "系统暴露", "description": "进入体内后的稳定性与选择性。"}],
        # Two option labels quoted verbatim, which is what triggers the drop.
        decision_context="不同场景会把重点推向不同方向：局部用药更看重盐/蛋白环境，系统暴露把血清稳定性放在前面。",
        question_kind="clarification", recommendation="我建议先从体外筛选起步。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    # The model's preamble is gone, as designed. The generated finding is not.
    assert "局部用药更看重" not in saved
    assert "daptomycin" in saved and "外膜" in saved
