"""The researcher agrees to a run, not to a summary of their own request.

The brief before the first generation kept coming out partial. One live run named the
batch size and the two hard gates, but not the length window the generator would get,
not what it would be conditioned on, and not what would come back at the end. A later
run named all five; prose instructions alone did not make it reliable. The fields are
now arguments, and the check sits on the generation rather than on asking, so ordinary
clarifications are untouched.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools

BRIEF = {"batch_size": 16, "length_range": [12, 20],
         "generator_constraints": "net positive charge, moderate hydrophobicity, no cysteine",
         "post_generation_checks": "serum MIC shift and hemolysis cannot be conditioned on; both are filtered or tested afterwards",
         "deliverables": ["candidates", "evaluation", "interactive_map", "experiment_plan"]}


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / "brief.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design a short peptide.", "brief-client", [])
    store.start(task["id"])
    return store, thread, task["id"]


def answer(store, question_id, text="Go"):
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", (text, question_id))


def test_the_first_generation_refuses_until_a_brief_was_put_to_the_researcher(workspace):
    store, thread, task = workspace
    with pytest.raises(ValueError, match="first generation in this research"):
        StudioTools(store, thread, task).prepare_candidates(16, 12, 20, "Bloodstream Klebsiella")


def test_the_message_names_every_field_the_researcher_needs(workspace):
    store, thread, task = workspace
    with pytest.raises(ValueError) as caught:
        StudioTools(store, thread, task).prepare_candidates(16, 12, 20, "Bloodstream Klebsiella")
    message = str(caught.value)
    for field in ("batch_size", "length_range", "generator_constraints",
                  "post_generation_checks", "deliverables"):
        assert field in message
    # And it says the correction path, so this is a checkpoint rather than a wall.
    assert "a correction is applied and generation proceeds" in message


def test_an_agreed_brief_lets_the_batch_run(workspace, monkeypatch):
    from studio import candidates
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    question = tools.ask_researcher("Run this batch?", "It defines the run.",
                                    [{"label": "Go", "description": "Run it."},
                                     {"label": "Change it", "description": "Adjust first."}],
                                    question_kind="decision", design_brief=BRIEF, recommendation='I would start from the first option and tighten it once results land.')
    answer(store, question["id"])
    monkeypatch.setattr(candidates, "prepare_candidates",
                        lambda *a, **k: {"attachment_id": "file-1", "count": 16})
    monkeypatch.setattr(tools, "evaluate_candidates", lambda **k: {"evaluation_id": "eval-1"})
    assert tools.prepare_candidates(16, 12, 20, "Bloodstream Klebsiella")["count"] == 16


def test_a_brief_still_waiting_for_an_answer_does_not_count(workspace):
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    tools.ask_researcher("Run this batch?", "It defines the run.",
                         [{"label": "Go", "description": "Run it."},
                          {"label": "Change it", "description": "Adjust first."}],
                         question_kind="decision", design_brief=BRIEF, recommendation='I would start from the first option and tighten it once results land.')
    with pytest.raises(ValueError, match="first generation in this research"):
        tools.prepare_candidates(16, 12, 20, "Bloodstream Klebsiella")


def test_an_ordinary_clarification_needs_no_brief(workspace):
    """The check is on generating, not on asking; intake questions are unaffected."""
    store, thread, task = workspace
    question = StudioTools(store, thread, task).ask_researcher(
        "Which organism should this target?", "It changes every downstream choice.",
        [{"label": "Klebsiella", "description": "Bloodstream isolates."},
         {"label": "Pseudomonas", "description": "Airway isolates."}], recommendation='I would start from the first option and tighten it once results land.')
    assert question["awaiting_user"] is True
    assert question["design_brief"] is None


def test_the_brief_reaches_the_researcher_intact(workspace):
    store, thread, task = workspace
    question = StudioTools(store, thread, task).ask_researcher(
        "Run this batch?", "It defines the run.",
        [{"label": "Go", "description": "Run it."}, {"label": "Change it", "description": "Adjust first."}],
        question_kind="decision", design_brief=BRIEF, recommendation='I would start from the first option and tighten it once results land.')
    saved = next(q for q in store.snapshot(thread)["questions"] if q["id"] == question["id"])
    # Every field the model wrote survives unchanged. The card may add its own computed
    # fields on top -- later_rounds marks what cannot be delivered before a candidate is
    # chosen -- and what this is guarding is that nothing written here is dropped or edited.
    assert {k: saved["payload"]["design_brief"][k] for k in BRIEF} == BRIEF
    assert saved["payload"]["design_brief"]["later_rounds"] == ["interactive_map"]


def test_a_later_batch_in_the_same_research_needs_no_new_brief(workspace, monkeypatch):
    from studio import candidates
    store, thread, task = workspace
    store.save_item(thread, task, "generation", "Candidate generation · earlier", "16 proposals", {})
    tools = StudioTools(store, thread, task)
    monkeypatch.setattr(candidates, "prepare_candidates",
                        lambda *a, **k: {"attachment_id": "file-2", "count": 8})
    monkeypatch.setattr(tools, "evaluate_candidates", lambda **k: {"evaluation_id": "eval-2"})
    assert tools.prepare_candidates(8, 12, 20, "Another round")["count"] == 8


def test_the_agreed_deliverables_reach_the_completion_review(tmp_path):
    """A brief that promised less than the researcher asked for went unnoticed because
    nothing put the agreed list back in front of the turn before it ended."""
    from studio.agent import agreed_deliverables

    empty = {"questions": []}
    assert agreed_deliverables(empty) == []
    pending = {"questions": [{"status": "pending", "payload": {"design_brief": BRIEF}}]}
    assert agreed_deliverables(pending) == []          # Not agreed until answered.
    answered = {"questions": [{"status": "answered", "payload": {"design_brief": BRIEF}}]}
    assert agreed_deliverables(answered) == BRIEF["deliverables"]
    # The most recent agreed brief wins when a research thread has more than one.
    later = {"questions": [{"status": "answered", "payload": {"design_brief": BRIEF}},
                           {"status": "answered", "payload": {"design_brief": {**BRIEF, "deliverables": ["candidates"]}}}]}
    assert agreed_deliverables(later) == ["candidates"]


def test_deliverables_are_a_list_the_researcher_can_read(workspace):
    """Prose here dropped items silently: one brief said "candidates, evaluation and a
    preferred pick" to a researcher who had asked for formulation, a construct and an
    experiment schedule as well."""
    store, thread, task = workspace
    question = StudioTools(store, thread, task).ask_researcher(
        "Run this batch?", "It defines the run.",
        [{"label": "Go", "description": "Run it."}, {"label": "Change it", "description": "Adjust first."}],
        question_kind="decision", design_brief=BRIEF, recommendation='I would start from the first option and tighten it once results land.')
    saved = next(q for q in store.snapshot(thread)["questions"] if q["id"] == question["id"])
    assert isinstance(saved["payload"]["design_brief"]["deliverables"], list)
    assert "interactive_map" in saved["payload"]["design_brief"]["deliverables"]


def test_the_brief_and_the_plan_speak_one_vocabulary():
    """A live turn was rejected with "'construct' is not one of [...]" because the
    brief could promise a deliverable the plan had no token for."""
    from studio.tools import TOOL_SPECS

    spec = next(s for s in TOOL_SPECS if s["name"] == "ask_researcher")
    brief = set(spec["parameters"]["properties"]["design_brief"]["properties"]["deliverables"]["items"]["enum"])
    plan = next(s for s in TOOL_SPECS if s["name"] == "update_research_plan")
    outputs = set(plan["parameters"]["properties"]["required_outputs"]["items"]["enum"])
    # Everything the researcher can be promised is either a plan output or explicitly
    # documented as living inside one.
    carried_inside = {"candidates", "experiment_plan"}
    assert brief - carried_inside <= outputs, brief - carried_inside - outputs
    described = spec["parameters"]["properties"]["design_brief"]["properties"]["deliverables"]["description"]
    assert "candidates is generation" in described
    assert "experiment_plan is delivered inside illustrated_report" in described


def test_a_batch_size_menu_is_the_first_batch_question_and_owes_the_brief(workspace):
    """Regression: told "BAK must stay ... now start designing candidates", a live turn
    stopped to ask "8 条 / 16 条 / 32 条" and nothing else. Both prose tests missed it
    -- the preamble named neither a number nor a length window, which is exactly what
    made the card worth so little. Someone approving a first batch has to see what
    will be generated, not only how many of it.
    """
    store, thread, task = workspace
    # These fixtures exercise Chinese cards; their researcher writes Chinese too.
    with store.connect(True) as db:
        db.execute("UPDATE messages SET text=? WHERE thread_id=? AND role='user'", ("请设计短肽。", thread))
    tools = StudioTools(store, thread, task)
    sizes = [{"label": "8 条", "description": "Fewer to screen."},
             {"label": "16 条", "description": "The balanced default."},
             {"label": "32 条", "description": "A wider first sweep."}]
    with pytest.raises(ValueError, match="batch_size"):
        tools.ask_researcher("你要按哪种首轮规模开始？", "It changes how many come back.", sizes,
                             question_kind="execution", recommendation="16 is the balanced start.")
    # The same menu carrying the brief is exactly what was wanted, so it goes through.
    asked = tools.ask_researcher("你要按哪种首轮规模开始？", "It changes how many come back.", sizes,
                                 question_kind="execution", design_brief=BRIEF,
                                 recommendation="16 is the balanced start.")
    assert asked["awaiting_user"]
    # A menu that is not about batch size is untouched.
    answer(store, asked["id"])
    tools.ask_researcher("Which organism first?", "It changes the panel.",
                          [{"label": "P. aeruginosa", "description": "Gram-negative first."},
                           {"label": "S. aureus", "description": "Gram-positive first."}],
                          recommendation="Start from the Gram-negative.")


def test_a_run_spelled_out_across_the_card_still_owes_the_brief(workspace):
    """Regression: a live turn put "首批 16 条" in the question and "12–16 个残基" in the
    option labels, so a test that read only decision_context found neither and let a
    length-window vote through with no brief behind it. The card is what the researcher
    reads; it is what the test reads.
    """
    store, thread, task = workspace
    # These fixtures exercise Chinese cards; their researcher writes Chinese too.
    with store.connect(True) as db:
        db.execute("UPDATE messages SET text=? WHERE thread_id=? AND role='user'", ("请设计短肽。", thread))
    tools = StudioTools(store, thread, task)
    windows = [{"label": "偏短一些", "description": "把窗口收窄到更靠近 12–16 个残基。"},
               {"label": "中等窗口", "description": "保留 16–20 个残基。"}]
    with pytest.raises(ValueError, match="generator_constraints"):
        tools.ask_researcher("首批 16 条你希望更偏短一点，还是允许稍长一点？", "它决定生成窗口。", windows,
                             decision_context="当前设计对象已明确：外用水凝胶。",
                             recommendation="先从中等窗口开始最稳妥。")
    asked = tools.ask_researcher("首批 16 条你希望更偏短一点，还是允许稍长一点？", "它决定生成窗口。", windows,
                                 decision_context="当前设计对象已明确：外用水凝胶。", question_kind="decision", design_brief=BRIEF,
                                 recommendation="先从中等窗口开始最稳妥。")
    assert asked["awaiting_user"]
    answer(store, asked["id"])
    # A question with a length window but no batch at all is not this question.
    tools.ask_researcher("这批要不要避开 12–16 个残基这一段？", "它只改一个约束。",
                         [{"label": "避开", "description": "跳过这一段。"},
                          {"label": "不避开", "description": "保留这一段。"}],
                         recommendation="先不避开。")


def test_answering_the_brief_card_is_the_authorisation_to_run_it(workspace):
    """Regression: a round answered the brief by picking an option and adding "we can
    only synthesise three peptides, please take it all the way to a protocol we can
    follow" — and the turn generated nothing, asking a further clarification about the
    protocol instead and leaving 2 of 11 stages with no candidates. The card exists so
    the researcher sees the run before it happens; answering it is not a step before
    another question.
    """
    from studio.input_needs import an_approved_batch_was_not_run as unrun, DEFERRED_ANSWERS
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    options = [{"label": "Stability-biased first batch", "description": "Bias toward surviving the process."},
               {"label": "Potency-biased first batch", "description": "Bias toward killing, screen stability later."}]
    asked = tools.ask_researcher("Which first batch?", "It fixes what the generator receives.", options,
                                 decision_context="Feed processing is the bottleneck, not potency.",
                                 question_kind="decision", design_brief=BRIEF, recommendation="Start from the stability bias.")
    assert unrun(store.snapshot(thread), task) is None, 'nothing is owed until they answer'
    answer(store, asked["id"], "Stability-biased first batch\n\nWe can only synthesise three peptides.")
    note = unrun(store.snapshot(thread), task)
    assert note and 'approved a first batch' in note and str(BRIEF['batch_size']) in note
    # Running it clears the debt, and so does having a batch already.
    assert unrun(store.snapshot(thread), task, {'prepare_candidates'}) is None
    store.save_item(thread, task, 'generation', 'Candidate generation', '16', {'summary': []})
    assert unrun(store.snapshot(thread), task) is None


def test_a_deferred_or_redirected_brief_is_not_an_approval(workspace):
    from studio.input_needs import an_approved_batch_was_not_run as unrun, DEFERRED_ANSWERS
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    options = [{"label": "Start here", "description": "Run it."}, {"label": "Narrow it", "description": "Tighten first."}]
    asked = tools.ask_researcher("Which first batch?", "It fixes what the generator receives.", options,
                                 decision_context="Nothing saved yet beyond the scope.",
                                 question_kind="decision", design_brief=BRIEF, recommendation="Start from the first.")
    answer(store, asked["id"], DEFERRED_ANSWERS[1])
    assert unrun(store.snapshot(thread), task) is None, 'a deferral has its own handling'
    answer(store, asked["id"], '先别生成，我想先看看文献。')
    assert unrun(store.snapshot(thread), task) is None, 'a free-text redirect is not an approval'


def test_a_batch_card_whose_numbers_sit_behind_a_verb_still_needs_its_brief(tmp_path):
    """A live card asked "第一次生成我按哪一版开跑？" with options "按现在这版直接开跑 16 条，12–24 aa",
    "收紧到更短一点 16 条，12–18 aa", "先多给一些 32 条，12–24 aa".

    Every count sat behind a verb the pattern did not list, so the card carried no design
    brief, the researcher answered it, and generation was refused a turn later for exactly
    the brief that card should have held. Three turns in and still no candidates.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, '即食肉制品表面喷涂抗菌肽，目标单核细胞增生李斯特菌，28 天冷藏。' * 2, 'request', [])
    store.start(task['id'])
    tools = StudioTools(store, thread, task['id'])
    card = dict(question='第一次生成我按哪一版开跑？', decision_context='我按驻留缓释路线来做。',
                recommendation='按现在这版开跑。',
                options=[{'label': '按现在这版直接开跑 16 条，12–24 aa', 'description': '偏阳离子、中等疏水。'},
                         {'label': '收紧到更短一点 16 条，12–18 aa', 'description': '更好合成。'},
                         {'label': '先多给一些 32 条，12–24 aa', 'description': '样本更大。'}])
    assert tools._first_batch_needs_a_brief(store.snapshot(thread), None, None, card['decision_context'],
                                            'decision', card['options'], card['question'], card['recommendation'])

    # Once a batch exists the same shape of card is an ordinary shortlist question.
    store.save_item(thread, task['id'], 'generation', 'Candidate generation', '16 candidates', {'schema': 'x'})
    later = dict(question='这 16 条里先合成哪 3 条？', decision_context='评估已完成。', recommendation='选 005/011/016。',
                 options=[{'label': '005 / 011 / 016', 'description': '三条比较臂。'},
                          {'label': '只做 016', 'description': '省钱。'}])
    assert not tools._first_batch_needs_a_brief(store.snapshot(thread), None, None, later['decision_context'],
                                                'decision', later['options'], later['question'], later['recommendation'])


# -- the brief in the researcher's own language ------------------------------------

CHINESE_REQUEST = ("我要针对临床分离的耐甲氧西林金黄色葡萄球菌（MRSA）设计一批抗菌肽候选，"
                   "用于皮肤创面的局部外用制剂。请从头走到尾：生成候选、做评估、选出首选、"
                   "给出外用制剂配方、设计重组表达的构建体，最后给一份完整报告和验证计划。")

OPTIONS = [{"label": "12–20 aa", "description": "保留足够结构空间，适合作为首轮探索。"},
           {"label": "12–16 aa", "description": "更短、更易合成，但结构空间更紧。"}]


@pytest.fixture
def chinese_workspace(tmp_path):
    store = StudioStore(tmp_path / "brief_zh.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, CHINESE_REQUEST, "brief-zh-client", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_an_english_brief_is_refused_when_the_researcher_writes_chinese(chinese_workspace):
    """Measured on a live run: both free-text fields came back as English prose.

    They carried no key=value, so the guard that says "write it in the researcher's
    language" passed them -- it was testing for parameter names, which is a different
    thing. The two lines that say what the generator was told and what it cannot
    promise are the point of the approval card, and they were the two not in Chinese.
    """
    store, thread, task = chinese_workspace
    english = dict(BRIEF,
                   generator_constraints="Length 12-20 aa enforced; bias toward Gram-positive, "
                                         "high-positive direction, medium hydrophobicity, low cysteine.",
                   post_generation_checks="MRSA MIC vs your clinical isolate, hemolysis, cytotoxicity, "
                                          "salt/serum/protease tolerance, solubility/handling.")
    with pytest.raises(ValueError) as raised:
        StudioTools(store, thread, task).ask_researcher(
            "首轮生成要用哪个长度窗口？", "它决定候选能否容纳阳离子和两亲面。", OPTIONS,
            decision_context="已检索 MRSA 外用相关文献，建议先用 12–20 aa 的探索窗。",
            recommendation="我建议先用 12–20 aa。", question_kind="decision", design_brief=english)
    message = str(raised.value)
    assert "generator_constraints" in message and "post_generation_checks" in message
    assert "Chinese" in message


def test_a_chinese_brief_keeps_its_english_technical_terms(chinese_workspace):
    """MRSA, HC50 and Gram-positive are what the field should say; translating them loses it.

    Deliberately dense in English terms -- well past the six-word floor -- because the
    floor alone would refuse this. What makes it acceptable is that it is a Chinese
    sentence carrying them, and that is the condition being tested.
    """
    store, thread, task = chinese_workspace
    chinese = dict(BRIEF,
                   generator_constraints="强制 12–20 aa；偏向 Gram-positive，净电荷 high-positive，"
                                         "medium hydrophobicity，low cysteine；salt 与 protease "
                                         "tolerance 不在生成时施加。",
                   post_generation_checks="对你临床分离株的 MRSA MIC、hemolysis、cytotoxicity、"
                                          "salt/serum/protease tolerance、solubility 与 handling，"
                                          "都只能后筛或做实验，生成时给不了保证。")
    assert len(__import__("re").findall(r"[A-Za-z][A-Za-z'-]*",
                                        chinese["generator_constraints"])) >= 6, (
        "if this sample drops under the six-word floor the test stops exercising the "
        "CJK condition and passes for the wrong reason")
    asked = StudioTools(store, thread, task).ask_researcher(
        "首轮生成要用哪个长度窗口？", "它决定候选能否容纳阳离子和两亲面。", OPTIONS,
        decision_context="已检索 MRSA 外用相关文献，建议先用 12–20 aa 的探索窗。",
        recommendation="我建议先用 12–20 aa。", question_kind="decision", design_brief=chinese)
    assert asked["awaiting_user"]


def test_an_english_brief_is_fine_for_a_researcher_writing_english(workspace):
    """The rule is the researcher's language, not Chinese; this must not become a tax."""
    store, thread, task = workspace
    asked = StudioTools(store, thread, task).ask_researcher(
        "Which length window should the first batch use?", "It sets the design space.",
        [{"label": "12-20 aa", "description": "Room for an amphipathic face."},
         {"label": "12-16 aa", "description": "Cheaper to synthesise, tighter space."}],
        decision_context="Pulled the topical-wound literature; 12-20 aa is the usual window.",
        recommendation="Start at 12-20 aa.", question_kind="decision", design_brief=BRIEF)
    assert asked["awaiting_user"]


def test_a_short_english_fragment_is_not_treated_as_a_language_leak(chinese_workspace):
    """"MRSA MIC; HC50" is the right content for the field, not a leak."""
    store, thread, task = chinese_workspace
    terse = dict(BRIEF, generator_constraints="12–20 aa；高净正电；无 Cys。",
                 post_generation_checks="MRSA MIC; HC50")
    asked = StudioTools(store, thread, task).ask_researcher(
        "首轮生成要用哪个长度窗口？", "它决定候选能否容纳阳离子和两亲面。", OPTIONS,
        decision_context="已检索 MRSA 外用相关文献，建议先用 12–20 aa 的探索窗。",
        recommendation="我建议先用 12–20 aa。", question_kind="decision", design_brief=terse)
    assert asked["awaiting_user"]


def test_every_batch_rejects_numeric_drift_before_generator_runs(workspace, monkeypatch):
    from studio import candidates
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    store.ask_question(thread, task, 'Confirm?', 'Run', [{'label': 'Go', 'description': 'Run'}], question_kind="decision", design_brief=BRIEF)
    question = store.snapshot(thread)['questions'][-1]['id']
    answer(store, question)
    store.save_item(thread, task, 'generation', 'Prior batch', '', {'attachment_id': 'old'})
    def must_not_run(*a, **kw):
        pytest.fail('Mismatch reached the generator')
    monkeypatch.setattr(candidates, 'prepare_candidates', must_not_run)
    with pytest.raises(ValueError, match='Generation parameters differ'):
        tools.prepare_candidates(8, 12, 20, 'context')
    with pytest.raises(ValueError, match='Generation parameters differ'):
        tools.prepare_candidates(16, 8, 25, 'context')


def test_dispatch_enforces_explicit_empty_scope(workspace):
    store, thread, task = workspace
    question = store.ask_question(thread, task, 'Confirm?', 'Run', [{'label': 'Go', 'description': 'Run'}], question_kind="decision", design_brief=BRIEF)
    store.submit(thread, 'No deliverables', 'answer-empty', [], question['id'], approved_deliverables=[])
    with pytest.raises(ValueError, match='outside the approved deliverables'):
        StudioTools(store, thread, task).call('prepare_candidates', {'count': 16, 'min_length': 12, 'max_length': 20, 'research_context': 'context'})
