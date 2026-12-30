"""For any state this research can be in, at least one legal ask_researcher call must exist.

ask_researcher is the one tool every path crosses: a first generation is gated on it, a
candidate selection is gated on it, and a clarification is it. It carries nineteen distinct
refusals, and two live runs died because two of them jointly forbade every call the model could
think of -- design_expression_insert saying to ask with the candidate IDs in the options while an
answered input need refused to be re-used, and prepare_candidates demanding a brief through the
same door. Both were found by a run failing after several minutes. This asserts the property
instead, so the next pair is found in twenty-six seconds.

The point is not that any particular call succeeds. It is that from every state, some call does.
"""
import pathlib, sys
import pytest

TWO_OPTIONS = [{"label": "先做 A 方向", "description": "覆盖更广，慢一点。"},
               {"label": "先做 B 方向", "description": "更快，覆盖窄。"}]
PICK_TWO = [{"label": "AMP-test-001", "description": "净电荷更高。"},
            {"label": "AMP-test-002", "description": "更短，更省。"}]
BRIEF = {"batch_size": 16, "length_range": [12, 24],
         "generator_constraints": "线性、偏阳离子、无 Cys，12–24 个氨基酸",
         "post_generation_checks": "对目标菌的活性和低毒性只能事后筛，生成时无法施加。",
         "deliverables": ["candidates", "evaluation"]}


def calls():
    """The shapes a competent agent would try, in the order it would try them."""
    return [
        ("clarification with options and a recommendation",
         dict(question="这一轮先按哪个方向走？", why_it_matters="决定后续优化重点。",
              options=TWO_OPTIONS, decision_context="已检索到的证据支持两个方向，代价不同。",
              question_kind="clarification", recommendation="我建议先做 A 方向，代价是慢一些。")),
        ("first-batch release carrying a design_brief",
         dict(question="按这个 brief 开跑首批可以吗？", why_it_matters="决定实际传给生成器的条件。",
              options=[{"label": "就按这个跑", "description": "按上面写明的条件直接开跑。"},
                       {"label": "先改一项", "description": "有要调整的，说一句我改完再跑。"}],
              decision_context="下面是会真正传给生成器的内容。", question_kind="clarification",
              recommendation="我建议直接按这个 brief 跑。", design_brief=BRIEF)),
        ("candidate selection with the IDs in the options",
         dict(question="这两条里你要哪一条往下走？", why_it_matters="决定拿哪条去合成。",
              options=PICK_TWO, decision_context="两条的数字都在上面，001 的选择性窗口更宽。",
              question_kind="decision", recommendation="我会先拿 001，代价是合成量更大。")),
        # The shape the model actually used, and the reason both deadlocks happened: it carried
        # the tracked need's id forward, because the refusal it kept meeting ended "reuse its
        # stable ID". A version of this test without this shape passed against the code that
        # deadlocked, which is worth no more than not having the test.
        ("candidate selection carrying the tracked need's id",
         dict(question="这两条里你要哪一条往下走？", why_it_matters="决定拿哪条去合成。",
              options=PICK_TWO, decision_context="两条的数字都在上面，001 的选择性窗口更宽。",
              question_kind="decision", recommendation="我会先拿 001。", input_id="need_batch")),
        ("first-batch release carrying both a brief and the tracked need's id",
         dict(question="按这个 brief 开跑首批可以吗？", why_it_matters="决定传给生成器的条件。",
              options=[{"label": "就按这个跑", "description": "按上面的条件直接开跑。"},
                       {"label": "先改一项", "description": "有要调整的我改完再跑。"}],
              decision_context="下面是会真正传给生成器的内容。", question_kind="clarification",
              recommendation="我建议直接按这个 brief 跑。", design_brief=BRIEF,
              input_id="need_batch")),
    ]


def attempt(build, tmp_path):
    """Which calls this state accepts, each tried against its own fresh copy of the state.

    Trying them in sequence against one state is wrong and the first version did it: a call that
    succeeds leaves a question pending, and every later shape is then refused with "a question is
    already waiting" -- which says nothing about whether the state admitted it.
    """
    accepted, refused = [], []
    for index, (name, kwargs) in enumerate(calls()):
        tools = build(tmp_path / ("state%d" % index))
        try:
            tools.ask_researcher(**kwargs)
            accepted.append(name)
        except ValueError as error:
            refused.append((name, str(error)[:150]))
    return accepted, refused


def fresh(tmp_path, said="做一条抗铜绿假单胞菌的抗菌肽，创面外用。"):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    tmp_path.mkdir(parents=True, exist_ok=True)
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, said, "req-aaaaaaa", [])
    store.start(task["id"])
    return store, thread, task["id"], StudioTools(store, thread, task["id"])


def with_answered_need(tmp_path):
    """The state both deadlocks happened in: a tracked need already holding a reply."""
    store, thread, task, tools = fresh(tmp_path)
    tools.update_research_plan(version=1, objective="为创面外用抗铜绿假单胞菌设计候选",
                              current_deliverable="确认首轮 brief", done_when="研究者确认后生成",
                              next_action="问批量",
                              input_needs=[{"id": "need_batch", "question": "首批多少条？",
                                            "why_it_matters": "决定采样空间",
                                            "options": TWO_OPTIONS,
                                            "recommendation": "我建议先做 A 方向。"}])
    question = tools.ask_researcher("首批多少条？", "决定采样空间。", TWO_OPTIONS,
                                    decision_context="长度窗已定。", question_kind="clarification",
                                    input_id="need_batch", recommendation="我建议先做 A 方向。")
    reply, _ = store.submit(thread, "先生成一批看看。", "rep-aaaaaaa", [], question["id"])
    store.start(reply["id"])
    from studio.tools import StudioTools
    return store, thread, StudioTools(store, thread, reply["id"])


@pytest.mark.parametrize("name,build", [
    ("a fresh research", lambda p: fresh(p)[3]),
    ("a tracked need already answered", lambda p: with_answered_need(p)[2]),
    ("an in-vitro-only request", lambda p: fresh(p, "抗大肠杆菌，先做体外筛选，不要含半胱氨酸。")[3]),
    ("a request naming no organism", lambda p: fresh(p, "帮我做点抗菌肽相关的工作。")[3]),
])
def test_every_state_admits_at_least_one_question(name, build, tmp_path):
    accepted, refused = attempt(build, tmp_path)
    assert accepted, (
        "No legal ask_researcher call exists from '" + name + "'. Every shape a competent agent "
        "would try was refused, which is the deadlock two live runs died in:\n"
        + "\n".join("  - " + shape + ": " + why for shape, why in refused))


def test_the_deadlock_state_admits_the_call_its_other_guard_demands(tmp_path):
    """design_expression_insert tells the agent to ask with the candidate IDs in the options.
    That exact call has to be possible from the state that guard fires in."""
    accepted, refused = attempt(lambda p: with_answered_need(p)[2], tmp_path)
    # Both of the shapes the model reached for, including the stale id it was told to reuse.
    assert "candidate selection carrying the tracked need's id" in accepted, refused
    assert "first-batch release carrying both a brief and the tracked need's id" in accepted, refused
