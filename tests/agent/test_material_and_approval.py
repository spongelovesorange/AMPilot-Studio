"""Two constraints a well-equipped lab still has: approval time and milligrams."""
import sys, pathlib

from amp.bench.material_and_approval import (in_vivo_asked_for, material_for_the_plan,
                                            approval_precedes_animal_work, GRAM_SCALE_MG)


def test_scope_comes_from_the_researcher_and_respects_a_negation():
    assert in_vivo_asked_for("从设计一路排到动物实验，越全面越好") == "动物实验"
    assert in_vivo_asked_for("we have a murine thigh model") == "murine"
    # Saying animal work is out of scope is also the researcher deciding.
    assert in_vivo_asked_for("这一轮不做动物实验") == ""
    assert in_vivo_asked_for("只做体外，暂不考虑动物实验") == ""
    assert in_vivo_asked_for("测一下 MIC 就行") == ""
    assert in_vivo_asked_for("No clinical-breakpoint or mouse-safety claims.") == ""
    assert in_vivo_asked_for("Do not add animal experiments to this food-film plan.") == ""
    assert in_vivo_asked_for("No regeneration. We will use a mouse model.") == "mouse"


def test_a_plan_with_no_dose_has_no_quantity_yet():
    """Inventing a dose to produce a number is the dishonest way to fill this gap."""
    plan = material_for_the_plan(isolates=20, in_vivo=True)
    assert "in_vivo_mg" not in plan
    assert plan["in_vivo_not_computed"]
    # The precondition still appears, because animal work is still in the plan.
    assert plan["approval"]["precondition"]


def test_in_vivo_work_always_carries_the_approval_precondition():
    for dose in (None, 10.0, 50.0):
        assert "approval" in material_for_the_plan(in_vivo=True, dose_mg_per_kg=dose)
    assert "approval" not in material_for_the_plan(isolates=20)


def test_the_arithmetic_is_checkable_by_hand():
    # 256 ug/mL top well x 0.1 mL x 2 (series) x 3 (dead volume) = 0.1536 mg per series.
    one = material_for_the_plan(isolates=1, replicates=1)
    assert abs(one["in_vitro_mg"] - 0.154) < 0.002
    assert abs(material_for_the_plan(isolates=20, replicates=3)["in_vitro_mg"] - 9.22) < 0.05
    # 10 mg/kg x 0.025 kg = 0.25 mg per dose; x8 x2 x3 x1.3 = 15.6 mg.
    vivo = material_for_the_plan(isolates=0, replicates=0, in_vivo=True, dose_mg_per_kg=10.0)
    assert abs(vivo["mg_per_animal_per_dose"] - 0.25) < 0.001
    assert abs(vivo["in_vivo_mg"] - 15.6) < 0.05


def test_it_says_which_constraint_actually_binds():
    """Calling material the bottleneck when one synthesis run covers the plan is false caution."""
    modest = material_for_the_plan(isolates=20, replicates=3, in_vivo=True, dose_mg_per_kg=10.0)
    assert modest["synthesis_scale_mg"] < GRAM_SCALE_MG
    assert modest["binding_constraint"] == "approval"
    # A dose-ranging study at an AMP-typical dose crosses gram scale, which changes the route.
    ranging = material_for_the_plan(isolates=20, replicates=3, in_vivo=True, dose_mg_per_kg=50.0,
                                    peptide_groups=4, doses_per_animal=6)
    assert ranging["synthesis_scale_mg"] > GRAM_SCALE_MG
    assert ranging["binding_constraint"] == "material"
    assert material_for_the_plan(isolates=20)["binding_constraint"] == "neither_yet"


def test_the_yield_carries_its_range_rather_than_promising_one_number():
    plan = material_for_the_plan(isolates=20, replicates=3, in_vivo=True, dose_mg_per_kg=10.0)
    low, high = plan["synthesis_scale_range_mg"]
    assert low < plan["synthesis_scale_mg"] < high
    assert plan["what_this_does_not_say"]


def test_approval_is_a_precondition_not_a_legal_opinion():
    for chinese in (True, False):
        text = approval_precedes_animal_work(chinese)
        assert text["not_a_legal_opinion"]
        assert text["same_numbers"]


def test_the_section_reaches_the_saved_document(tmp_path):
    """A unit test on the renderer proves the text exists, not that it was saved.

    A previous section was assembled correctly and silently discarded before the artifact was
    written, and the unit tests stayed green the whole time. What matters is the document the
    researcher opens, so this asserts against the exported HTML.
    """
    from runtime.studio_store import StudioStore
    from studio.reports import assemble_report, report_html
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "做一条抗鲍曼不动杆菌的抗菌肽，从设计一路排到动物实验", "first", [])
    store.start(task["id"])
    doc = assemble_report(store, thread, task["id"], "方案", [{"heading": "目的", "content": "测试用。"}])
    html = report_html(store, thread, doc["artifact_id"])
    assert "用量与审批" in html
    assert "伦理委员会" in html and "合成规模" in html

    other = store.create_thread()["id"]
    task2, _ = store.submit(other, "只测体外 MIC，这一轮不做动物实验", "first", [])
    store.start(task2["id"])
    doc2 = assemble_report(store, other, task2["id"], "方案", [{"heading": "目的", "content": "测试用。"}])
    assert "用量与审批" not in report_html(store, other, doc2["artifact_id"])
