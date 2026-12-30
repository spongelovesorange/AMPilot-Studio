"""The measured window is inverted and the answer reads as a choice between candidates.

A researcher imported their own results for two candidates and asked what to do next:
001 at MIC >256 µg/mL with HC50 32, 002 at MIC 128 with HC50 96. Both lyse red cells
below the concentration that kills the bacterium, so neither has a therapeutic window and
no formulation change makes one. The turn read the numbers correctly -- it treated the
censored >256 as a bound and used measured values over predicted ones -- and published
"002 比 001 更好…002 同时更有活性、也更不伤红细胞". Asked again, it opened with "002 现在更像
主线，001 更像退场对照". Both are comparisons between two dead candidates written as a path
forward, and neither mentioned that each HC50 sits below its own MIC.

translation_risk.lysis_below_the_target already computes exactly this and gets it right;
it is reached only from report assembly, and these turns called update_research_plan and
ask_researcher. So the finding is taken from the saved measurements instead, which is the
rule the rest of this codebase follows: anything that must always happen keys off saved
state, never off which tool a turn happens to call.
"""
import json
import pathlib
import tempfile

from amp.bench.translation_risk import inverted_window_lines, inverted_windows, named_in

MEASURED = [
    {"candidate_id": "AMP-a9a3fc-001", "endpoint": "MIC", "value": 256.0, "unit": "ug/mL",
     "qualifier": ">", "organism": "Pseudomonas aeruginosa PAO1"},
    {"candidate_id": "AMP-a9a3fc-001", "endpoint": "MIC", "value": 256.0, "unit": "ug/mL",
     "qualifier": ">", "organism": "Pseudomonas aeruginosa ATCC 27853"},
    {"candidate_id": "AMP-a9a3fc-001", "endpoint": "HC50", "value": 32.0, "unit": "ug/mL",
     "qualifier": "=", "organism": "human erythrocytes"},
    {"candidate_id": "AMP-a9a3fc-002", "endpoint": "MIC", "value": 128.0, "unit": "ug/mL",
     "qualifier": "=", "organism": "Pseudomonas aeruginosa PAO1"},
    {"candidate_id": "AMP-a9a3fc-002", "endpoint": "HC50", "value": 96.0, "unit": "ug/mL",
     "qualifier": "=", "organism": "human erythrocytes"},
]


def test_both_candidates_are_called_inverted_and_the_censored_mic_is_kept_honest():
    found = inverted_windows(MEASURED)
    assert [f["candidate_id"] for f in found] == ["AMP-a9a3fc-001", "AMP-a9a3fc-002"]
    # ">256" is a lower bound, so it widens the gap rather than making it unreadable, and it
    # is carried as a bound so the printed line can say "≥256" instead of claiming equality.
    assert found[0]["mic_is_a_bound"] is True and found[0]["fold"] == 8.0
    assert found[1]["mic_is_a_bound"] is False and found[1]["fold"] == 1.3
    zh = inverted_window_lines(found, True)
    assert "HC50 32 µg/mL < MIC ≥256 µg/mL" in zh
    assert "HC50 96 µg/mL < MIC 128 µg/mL" in zh
    # The two things the live answers left out: that it holds for both, and that the fix is
    # the sequence rather than the formulation.
    assert "比较不构成一个往下走的选项" in zh and "要改的是序列本身" in zh
    en = inverted_window_lines(found, False)
    assert "not a way forward" in en and "the sequence itself has to change" in en


def test_only_one_inverted_candidate_does_not_claim_the_comparison_is_dead():
    one = inverted_windows([r for r in MEASURED if r["candidate_id"].endswith("001")])
    assert len(one) == 1
    assert "比较不构成" not in inverted_window_lines(one, True)
    assert "not a way forward" not in inverted_window_lines(one, False)


def test_it_is_only_claimed_where_the_arithmetic_is_unarguable():
    """A qualifier or a unit that leaves the ratio open is skipped, not guessed.

    A false "there is no window" costs the researcher a sequence that was actually alive,
    which is worse than saying nothing, so each of these returns nothing at all.
    """
    mic = {"candidate_id": "AMP-1-001", "endpoint": "MIC", "value": 128.0, "unit": "ug/mL",
           "qualifier": "="}
    # HC50 ">64" could sit above the MIC.
    assert inverted_windows([mic, dict(mic, endpoint="HC50", value=64.0, qualifier=">")]) == []
    # A MIC of "<128" could sit below the HC50.
    assert inverted_windows([dict(mic, qualifier="<"), dict(mic, endpoint="HC50", value=64.0)]) == []
    # µM against µg/mL is not a comparison without the peptide's mass.
    assert inverted_windows([mic, dict(mic, endpoint="HC50", value=8.0, unit="uM")]) == []
    # mg/L is µg/mL under another name, and both spellings of mu are the same unit.
    assert len(inverted_windows([dict(mic, unit="mg/L"), dict(mic, endpoint="HC50", value=64.0)])) == 1
    assert len(inverted_windows([dict(mic, unit="µg/mL"), dict(mic, endpoint="HC50", value=64.0,
                                                               unit="μg/mL")])) == 1
    # A window the right way round, and a candidate with only one of the two endpoints.
    assert inverted_windows([mic, dict(mic, endpoint="HC50", value=512.0)]) == []
    assert inverted_windows([dict(mic, endpoint="HC50", value=8.0)]) == []
    # The lowest MIC across strains decides, so a candidate is called inverted only when it
    # is inverted against every strain tested: HC50 64 sits above the 32 MIC on one of them.
    assert inverted_windows([mic, dict(mic, value=32.0), dict(mic, endpoint="HC50", value=64.0)]) == []
    # Saved rows arrive wrapped in a payload, which is the shape the snapshot actually holds.
    wrapped = [{"payload": r} for r in MEASURED]
    assert len(inverted_windows(wrapped)) == 2


def test_the_text_scoping_only_speaks_about_candidates_the_text_discusses():
    found = inverted_windows(MEASURED)
    # The bare tail is how both the researcher and the model refer to a candidate in chat.
    assert len(named_in(found, "001 我先按原计划做下去。")) == 1
    assert len(named_in(found, "按实测看，002 比 001 更好。")) == 2
    assert named_in(found, "我把制剂方案记下来了。") == []
    # Not a substring of a longer number: "1001" is not "001".
    assert named_in(found, "总共 1001 条序列。") == []


def _thread_with_measurements(tmp):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计抗铜绿假单胞菌的抗菌肽，走重组表达。", "req-aaaaaaa", [])
    store.start(task["id"])
    store.add_attachment(thread, "measured.csv", "measured.csv", {"bytes": 1}, "file_m1", task["id"])
    store.import_measurements(thread, "file_m1",
                              [dict(r, row_index=i) for i, r in enumerate(MEASURED)])
    return store, thread, task


def test_the_finding_reaches_the_card_the_researcher_answers():
    """The live card offered three options over a preamble calling 002 the main line.

    Two of the three -- write it up, re-measure in more conditions -- spend effort on a
    candidate with no window, and the researcher clicks one of them. The options are left as
    written, since iterating the sequence is among them; what the card was missing is the
    basis of the choice, which is the field it already has for exactly that.
    """
    from studio.tools import StudioTools
    store, thread, task = _thread_with_measurements(pathlib.Path(tempfile.mkdtemp()))
    StudioTools(store, thread, task["id"]).ask_researcher(
        "001 和 002 的实测都导入了；下一步你想先做哪一件？", "决定下一轮把力气花在哪里。",
        [{"label": "围绕 002 再优化一轮", "description": "把 002 作为主线继续改，001 保留为对照。"},
         {"label": "先写成交接/总结", "description": "把这组实测结果和构建状态固定下来。"},
         {"label": "先补条件复测", "description": "在你关心的液体条件或更多菌株上复测。"}],
        decision_context="002 现在更像主线，001 更像退场对照。",
        question_kind="decision", recommendation="我建议先围绕 002 再优化一轮。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "HC50 32 µg/mL < MIC ≥256 µg/mL" in saved and "HC50 96 µg/mL < MIC 128 µg/mL" in saved
    assert "要改的是序列本身" in saved
    # Marked to be read before the prose above it. The notices are folded onto the end of
    # decision_context on purpose -- every rule that can blank that field runs first -- so
    # the marker carries what the position cannot, and the block's own wording points up at
    # the comparison it refutes.
    assert "**先说这一条：实测的窗口是倒挂的。**" in saved
    assert "上面每一条都是这样" in saved


def test_only_the_conclusion_suppresses_it_not_a_restated_number():
    """A turn can print "HC50 低于 MIC" and still call one of them the better candidate.

    The live one did exactly that, so the comparison alone does not count as having made the
    point -- what has to reach the researcher is that there is no window and that the
    sequence is the only thing that moves it.
    """
    from amp.bench.translation_risk import SAYS_IT_ALREADY
    assert not SAYS_IT_ALREADY.search("001 的 HC50 低于 MIC，但 002 更好。")
    assert not SAYS_IT_ALREADY.search("HC50 is below the MIC, but 002 is the better candidate.")
    for said in ("两条都是倒挂的。", "两条都没有可用的窗口。", "要改的是序列本身。",
                 "the window is inverted", "an inverted window", "no usable window",
                 "the sequence itself has to change"):
        assert SAYS_IT_ALREADY.search(said), said


def test_a_card_that_already_says_it_is_not_told_twice():
    from studio.tools import StudioTools
    store, thread, task = _thread_with_measurements(pathlib.Path(tempfile.mkdtemp()))
    StudioTools(store, thread, task["id"]).ask_researcher(
        "001 和 002 的窗口都是倒挂的，下一轮往哪个方向改？", "决定下一轮的生成条件。",
        [{"label": "降净电荷", "description": "把净电荷降到 +4~+5 再生成一轮。"},
         {"label": "缩短疏水段", "description": "打断连续疏水面再生成一轮。"}],
        decision_context="001 和 002 的 HC50 都低于各自的 MIC，两条都没有可用的窗口。",
        question_kind="decision", recommendation="我建议先降净电荷。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert saved.count("没有可用的窗口") == 1 and "实测的窗口是倒挂的" not in saved


def test_a_card_about_something_else_is_not_interrupted():
    from studio.tools import StudioTools
    store, thread, task = _thread_with_measurements(pathlib.Path(tempfile.mkdtemp()))
    StudioTools(store, thread, task["id"]).ask_researcher(
        "表达宿主用 BL21(DE3) 还是 SHuffle T7？", "决定二硫键在胞内还是体外折叠。",
        [{"label": "BL21(DE3)", "description": "常规高表达，包涵体后体外折叠。"},
         {"label": "SHuffle T7", "description": "胞质氧化环境，可能直接拿到折叠产物。"}],
        decision_context="两个宿主的差别在二硫键折叠的位置。",
        question_kind="decision", recommendation="我建议先用 BL21(DE3)。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]["decision_context"]
    assert "倒挂" not in saved


def test_the_finding_reaches_the_model_before_it_writes_the_plan(tmp_path):
    """Appended to the answer, it arrived too late to change the plan it contradicts.

    A live turn read an inverted window on both candidates and wrote "只保留 010 做水凝胶优化
    ... 看制剂能不能救回来" -- a four-step release and matrix-interference study -- with the
    paragraph saying formulation cannot move this ratio printed underneath it. The researcher
    reads the plan; the plan is the actionable part. So the finding is put in the turn's own
    context the way next_step already is, computed from saved measurements rather than left
    for the model to notice, and it has to survive redaction to get there.
    """
    from studio.agent import context_messages
    store, thread, task = _thread_with_measurements(tmp_path)
    system = context_messages(store.snapshot(thread))[0]["content"]
    assert "measured_window_is_inverted" in system
    payload = json.loads(system[system.index("Current research data"):].split("\n", 1)[1])
    assert [f["candidate_id"] for f in payload["measured_window_is_inverted"]] == [
        "AMP-a9a3fc-001", "AMP-a9a3fc-002"]
    note = payload["measured_window_is_inverted_note"]
    # The three things the live plan did anyway.
    assert "Do not propose formulation work" in note
    assert "release study" in note and "another round" in note
    assert "not a way forward" in note


def test_a_research_with_no_inverted_window_carries_no_such_note(tmp_path):
    """It is a finding, not a standing warning: nothing to say, nothing said."""
    from studio.agent import context_messages
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "clean.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计抗菌肽", "req-aaaaaaa", [])
    store.start(task["id"])
    assert "measured_window_is_inverted" not in context_messages(store.snapshot(thread))[0]["content"]
