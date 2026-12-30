"""What a first-round brief may promise, and what reads as a request for a map.

A thread opened with "设计一条 44-48 aa 的抗菌肽，抗铜绿假单胞菌，走 E. coli 重组表达".
Its first-round brief listed the plasmid construct map under 交付 -- what you get back --
before a single candidate existed. The researcher read the card and said "我这一轮拿不到
质粒构建图吧 生成在后面吧". Two separate mistakes put it there:

  1. 表达 was a deliverable word for interactive_map, so "走重组表达" -- a production
     route -- was read as asking for the map, exactly the way "创面外用" was once read as
     asking for a formulation.
  2. Even asked for outright, a construct is built for one peptide and a formulation is
     developed for one peptide, so neither can be this round's output while the batch that
     would supply the candidate is what this round is releasing.
"""
import pathlib
import tempfile

from studio.tools import StudioTools

BRIEF = {"batch_size": 8, "length_range": [44, 48],
         "generator_constraints": "净电荷偏正，避免连续疏水段，不引入半胱氨酸。",
         "post_generation_checks": "铜绿假单胞菌活性与溶血都要实验测，生成阶段无法条件化。",
         "deliverables": ["candidates", "evaluation", "interactive_map", "illustrated_report"]}


def test_a_production_route_is_not_a_request_for_a_plasmid_map():
    named = StudioTools.DELIVERABLE_WORDS["interactive_map"]
    assert not any(word in "走 E. coli 重组表达" for word in named)
    # Everything that genuinely asks for the map still does, including the two phrases that
    # contain 表达 but carry a real deliverable noun as well.
    for asked in ("帮我做表达载体", "要表达质粒图", "最后要能下单做基因合成",
                  "做个构建体", "用 pET 系统表达"):
        assert any(word in asked for word in named), asked


def _released(deliverables, *, done=(), chose="", asked="设计一条 44-48 aa 抗铜绿假单胞菌的肽，走 E. coli "
                                          "重组表达，最后要质粒构建图和一份交接文档。"):
    import json
    from runtime.studio_store import StudioStore
    store = StudioStore(pathlib.Path(tempfile.mkdtemp()) / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, asked, "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    with store.connect(True) as db:
        for stage in done:
            store.event(db, thread, "research.milestone", {"kind": stage}, task["id"])
        if chose:
            # A shortlist counts when it is written down, not when a milestone says so --
            # which is the same condition the deferral rule reads, so the test has to make
            # the real state rather than assert the milestone.
            from runtime.studio_store import encode, now, uid
            db.execute("INSERT INTO decisions(id,thread_id,title,payload,created) VALUES(?,?,?,?,?)",
                       (uid("decision"), thread, "选定候选",
                        encode({"action": "user_choice", "answer": chose}), now()))
    tools.ask_researcher(
        "这批先按 8 条 44-48 aa 跑，可以吗？", "决定这一轮生成器收到什么。",
        [{"label": "按这个跑", "description": "8 条，44-48 aa。"},
         {"label": "先放宽长度", "description": "先看更长的窗口。"}],
        decision_context="已经查过先例，准备释放第一批。",
        question_kind="decision", recommendation="我建议按这个跑。",
        design_brief={**BRIEF, "deliverables": list(deliverables)})
    return (store.snapshot(thread).get("questions") or [])[-1]["payload"]["design_brief"]


def test_the_first_round_brief_does_not_promise_what_needs_a_chosen_candidate():
    brief = _released(["candidates", "evaluation", "interactive_map", "formulation",
                       "illustrated_report"])
    # Kept in deliverables: the researcher asked for them, and dropping an item from that
    # list is how a stated deliverable disappears.
    assert "interactive_map" in brief["deliverables"] and "formulation" in brief["deliverables"]
    # But marked as waiting on a candidate, so the card stops printing them as this run's output.
    assert brief["later_rounds"] == ["interactive_map", "formulation"]
    # A report over the batch is not candidate-dependent and is left alone.
    assert "illustrated_report" not in brief["later_rounds"]


def test_once_a_candidate_is_chosen_nothing_is_deferred():
    brief = _released(["candidates", "evaluation", "interactive_map", "formulation"],
                      done=("generation", "characterization"), chose="先推 AMP-a9a3fc-001")
    assert "later_rounds" not in brief


def test_a_brief_that_asks_for_neither_gets_no_deferral_line():
    brief = _released(["candidates", "evaluation"],
                      asked="设计一条 44-48 aa 抗铜绿假单胞菌的肽，先看看能生成出什么。")
    assert "later_rounds" not in brief


def test_a_map_the_researcher_did_ask_for_is_added_back_and_then_deferred():
    """The two rules in order: what they asked for survives a brief that omits it, and only
    then is it marked as waiting on a candidate. Getting this backwards would silently drop
    the map instead of scheduling it.
    """
    brief = _released(["candidates", "evaluation"])
    assert "interactive_map" in brief["deliverables"]
    assert brief["later_rounds"] == ["interactive_map"]
