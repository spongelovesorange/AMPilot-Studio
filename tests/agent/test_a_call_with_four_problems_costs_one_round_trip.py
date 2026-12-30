"""Everything wrong with one call is reported at once, not one thing per round-trip.

A live intake turn died with nothing asked. ask_researcher was refused four times, each
time for the next rule down -- no recommendation, then generator_constraints written as
"charge_bin=positive", then the same two again -- and between them prepare_candidates was
refused twice for needing the brief first. The turn spent its budget on the conversation
about how to ask the question and never asked it.

The first refusal's text even warned about the second in prose ("Pass recommendation in
the same call ... finding that out on the next attempt costs another round-trip"), which
is the patch this replaces. Pydantic reports every field error in a model rather than the
first; a call with four fixable problems should cost one round-trip, not four.

Only the checks that judge THIS call's arguments are collected. The other eight refusals
in ask_researcher say the question should not be asked at all -- already answered, a
duplicate, dossiers unread -- and each is a different decision rather than another thing
to fix in the same call.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools


# Long enough to count as a detailed request, which is what makes a thin decision_context
# a refusal: someone who wrote this much is owed more than a progress line.
DETAILED = ("我们做烧伤创面感染，主要病原是临床分离的耐药铜绿假单胞菌，碳青霉烯和氨基糖苷都耐。"
            "想设计一批抗菌肽候选。长度最好十六到二十四个氨基酸，太长合成和表达都贵。溶血性必须"
            "很低，因为后面要上小鼠烧伤模型，动物伦理那边卡得很死。创面有渗出液，蛋白酶和盐都高，"
            "希望在那个环境里还能起作用。我们实验室能做最小抑菌浓度、生物膜和溶血，做不了动物药代。")


def tools(tmp_path, prompt=DETAILED):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, prompt, "request-id", [])
    store.start(task["id"])
    return StudioTools(store, thread, task["id"])


BAD_BRIEF = {"batch_size": 16, "length_range": [16, 24],
             "generator_constraints": "charge_bin=positive; cys_bin=low; hydrophobicity_bin=medium",
             "post_generation_checks": "低溶血只能生成后筛",
             "deliverables": ["candidates", "evaluation"]}


def test_every_problem_comes_back_in_one_refusal(tmp_path):
    """No recommendation and parameter names in the brief -- the two the live turn hit, in
    that order, one round-trip apart. A missing decision_context is not among them: the
    server fills that one from saved state rather than refusing, which is the right
    treatment and is why it is not collected here."""
    with pytest.raises(ValueError) as raised:
        tools(tmp_path).ask_researcher(
            "这个首轮 brief 可以直接开始吗？", "它决定这一轮生成什么。",
            [{"label": "按这个 brief 开始", "description": "16 条。"},
             {"label": "改小批量", "description": "先跑 8 条。"}],
            decision_context="", recommendation="", design_brief=BAD_BRIEF)
    said = str(raised.value)
    assert "recommends none of them" in said, "the missing recommendation"
    assert "generator's parameter names" in said, "the brief written in parameter names"
    assert "2 reasons" in said
    assert "fix them together" in said
    assert said.count("\n\n1.") == 1 and "\n\n2." in said, 'numbered, so none of them is missed'


def test_one_problem_is_reported_on_its_own(tmp_path):
    """A single fault should not arrive dressed as a list of one."""
    with pytest.raises(ValueError) as raised:
        tools(tmp_path).ask_researcher(
            "这个首轮 brief 可以直接开始吗？",
            "它决定这一轮生成什么、之后交付什么，也决定后面筛什么。",
            [{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
             {"label": "改小批量", "description": "先跑 8 条。"}],
            decision_context="这一轮还没有检索或保存任何东西。按你给的条件：16–24 aa，"
                             "低溶血是生成后才能筛的，创面渗出液的盐和蛋白酶要靠实验验证。"
                             "这个选择决定第一批的规模。",
            recommendation="", design_brief={**BAD_BRIEF, "generator_constraints":
                                             "偏阳离子、适度疏水、不含半胱氨酸"})
    said = str(raised.value)
    assert "recommends none of them" in said
    assert "fix them together" not in said and "\n\n1." not in said


def test_a_well_formed_call_is_not_refused(tmp_path):
    asked = tools(tmp_path).ask_researcher(
        "这个首轮 brief 可以直接开始吗？",
        "它决定这一轮生成什么、之后交付什么，也决定后面筛什么。",
        [{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
         {"label": "改小批量", "description": "先跑 8 条，看得更细。"}],
        decision_context="这一轮还没有检索或保存任何东西。按你给的条件：16–24 aa，低溶血只能"
                         "生成后筛，创面渗出液的盐和蛋白酶要靠实验验证。这个选择决定第一批规模。",
        recommendation="按这个 brief 开始：16 条足够看清分布，代价是比 8 条多花几分钟。",
        design_brief={**BAD_BRIEF, "generator_constraints": "偏阳离子、适度疏水、不含半胱氨酸"})
    assert asked["id"]


def test_the_guards_are_not_folded_in_with_them(tmp_path):
    """A question that was already asked is not a call to fix -- it is a call not to make.
    Collecting it with the fixable ones would tell the model to repair something that
    should not be repeated at all."""
    instrument = tools(tmp_path)
    good = dict(question="这个首轮 brief 可以直接开始吗？",
                why_it_matters="它决定这一轮生成什么、之后交付什么，也决定后面筛什么。",
                options=[{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
                         {"label": "改小批量", "description": "先跑 8 条，看得更细。"}],
                decision_context="这一轮还没有检索或保存任何东西。按你给的条件：16–24 aa，低溶血"
                                 "只能生成后筛，创面渗出液的盐和蛋白酶要靠实验验证。",
                recommendation="按这个 brief 开始：16 条足够看清分布。",
                design_brief={**BAD_BRIEF, "generator_constraints": "偏阳离子、适度疏水、无半胱氨酸"})
    instrument.ask_researcher(**good)
    with pytest.raises(ValueError) as raised:
        instrument.ask_researcher(**good)
    assert "already asked" in str(raised.value)
    assert "fix them together" not in str(raised.value)


# --- The same rule, for the input needs a plan update carries ---------------------------

def a_need(**over):
    """The entry from the live run, before either refusal."""
    return {"id": "formulation_context", "question": "这批肽主要要放到什么场景里做制剂比较？",
            "why_it_matters": "表面固定、局部给药和仅做储存稳定性的文献与载体不一样。",
            "question_kind": "clarification", "scope": "current_request", "status": "open",
            **over}


def test_an_input_need_reports_its_presentation_problems_together(tmp_path):
    """Two refusals in a row on one entry, in a live run.

    update_research_plan was told the need stored no options; it added three; it was then
    told the need recommended none of them. The two rules are written as mutually exclusive
    -- fewer than two options, or two or more without a recommendation -- so fixing the first
    lands exactly on the second. Both are true of the entry the model actually sent.
    """
    from studio.input_needs import revise_input_needs
    with pytest.raises(ValueError) as raised:
        revise_input_needs([a_need()], [], {"messages": []}, [])
    said = str(raised.value)
    assert "stores no options" in said
    assert "recommends none of them" in said
    assert "2 reasons" in said and "fix them together" in said


def test_an_entry_missing_only_the_recommendation_is_told_only_that(tmp_path):
    from studio.input_needs import revise_input_needs
    options = [{"label": "材料表面", "description": "做成涂层或接枝，看表面保留与抗生物膜。"},
               {"label": "局部伤口", "description": "局部给药，看渗出液里的滞留与释放。"}]
    with pytest.raises(ValueError) as raised:
        revise_input_needs([a_need(options=options)], [], {"messages": []}, [])
    said = str(raised.value)
    assert "recommends none of them" in said
    assert "stores no options" not in said
    assert "fix them together" not in said


def test_a_presentable_entry_is_accepted(tmp_path):
    from studio.input_needs import revise_input_needs
    need = a_need(options=[{"label": "材料表面", "description": "做成涂层或接枝。"},
                           {"label": "局部伤口", "description": "局部给药，看滞留与释放。"}],
                  recommendation="先按材料表面走：你给的场景是导管/材料，表面保留的证据最贴近。")
    kept = revise_input_needs([need], [], {"messages": []}, [])
    assert kept and kept[0]["id"] == "formulation_context"


# --- Unread dossiers belong on the list, because the question survives them ---------------

CANDIDATES = [{"candidate_id": "AMP-8f9335-001", "sequence": "KLTGAGKGIPKVASALK"},
              {"candidate_id": "AMP-8f9335-002", "sequence": "SLFSDVKKKLADAAKKSAPG"}]


def a_run_with_an_unread_batch(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DETAILED, "request-id", [])
    store.start(task["id"])
    # The batch already exists, so this is not a first-batch approval question -- that guard
    # is a different refusal and would fire first.
    store.save_item(thread, task["id"], "generation", "Candidate generation", "2 candidates",
                    {"candidates": CANDIDATES})
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "2 candidates",
                    {"summary": CANDIDATES, "candidates": CANDIDATES})
    return StudioTools(store, thread, task["id"])


def test_unread_dossiers_arrive_with_the_other_fixes(tmp_path):
    """The live sequence: refused for a thin decision_context, fixed, then refused again for
    unread dossiers. Both were true of the first call. Every other refusal kept separate ends
    with the model doing something else; this one ends with it asking the same question, which
    is what makes it one of the things to fix rather than a different decision."""
    with pytest.raises(ValueError) as raised:
        a_run_with_an_unread_batch(tmp_path).ask_researcher(
            "先用哪几条往下走？", "这决定后面做什么。",
            [{"label": "001", "description": "AMP-8f9335-001 单独推进。"},
             {"label": "002", "description": "AMP-8f9335-002 单独推进。"}],
            decision_context="", recommendation="", question_kind="decision")
    said = str(raised.value)
    assert "read actual predictions and risk dossiers" in said
    assert "decision_context" in said
    assert "fix them together" in said


def test_dossiers_unread_on_its_own_is_still_said_on_its_own(tmp_path):
    with pytest.raises(ValueError) as raised:
        a_run_with_an_unread_batch(tmp_path).ask_researcher(
            "先用哪几条往下走？",
            "这决定后面合成或构建哪几条，也决定实验排期和花费。",
            [{"label": "001", "description": "AMP-8f9335-001 单独推进，最省样品。"},
             {"label": "002", "description": "AMP-8f9335-002 单独推进，电荷更高。"}],
            decision_context="这一轮生成并评估了两条候选。两条都满足你给的长度窗和无 Cys 约束，"
                             "差别在净电荷和疏水性，这个选择决定后面合成哪一条。",
            recommendation="先取 001：它的疏水性更低，更贴近你要的低溶血方向。",
            question_kind="decision")
    said = str(raised.value)
    assert "read actual predictions and risk dossiers" in said
    assert "fix them together" not in said
