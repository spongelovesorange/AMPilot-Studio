"""A stage that needs the researcher is a need this run owns, not a tool the model may skip.

化学合成还是重组这个问题呢, asked six times. Each previous round improved the question: the
production stage got one, the options got this batch's own chemistry, the wording stopped
asking permission. None of that changed whether it was asked. next_step computed the
question from saved state and handed it to the model as prose with a note requesting a card,
and the model wrote a route into the handoff instead -- a run that had never been asked
anything closed on 交接里已记录生产路线：化学合成.

Five guards had been written across those reports and none could hold, because each one
looks at a single action and none of them sees a stage go past. So the question stops being
a tool call the model elects to make. It is an open input need computed from state: the turn
does not count as finished while it is open, and if the model reaches the end without asking,
the loop's own ask_researcher puts the card up. That is the shape LangChain's
human-in-the-loop middleware uses -- the interrupt runs in the after_model hook, before any
tool executes, rather than being offered to the model as something to call.

The id carries which batch the question is about, so it is answered once for a given set of
candidates and asked again when the set changes: a second batch with different chemistry is
a different question, not one already settled.
"""
import ast
import json
import pathlib

import pytest

from studio.input_needs import pending_input_needs, the_need_a_stage_implies

TASK = "task_one"
ROOT = pathlib.Path(__file__).resolve().parents[2]


def chemistry(**overrides):
    return {"residue_alphabet": "standard_amino_acids", "chirality": "L_amino_acids",
            "cyclization": "linear", "disulfide_bonds": [], "modifications": [], **overrides}


def at_the_production_stage(item_id="research_first", plan=None, questions=(), **step):
    """A snapshot whose computed next step is the production route question."""
    from studio.next_step import production_question
    snapshot = {"research_items": [{"id": item_id, "kind": "evaluation", "payload": {
        "summary": [{"candidate_id": "AMP-x-001", "length": 21, "net_charge_at_ph_7_4": 6.0}],
        "candidates": [{"candidate_id": "AMP-x-001",
                        "dossier": {"candidate_dossier": {"candidate_chemistry": chemistry()}}}]}}],
        "questions": list(questions),
        "plan": {"delivery_task_id": TASK, "input_needs": list(plan or [])}}
    question = production_question(snapshot)
    assert question, "the fixture no longer reaches the route question"
    carried = {"key": "production", "needs_the_researcher": True, **question, **step}
    # Both, because they are computed together and read separately: next_step names one thing
    # for the interface, stage_questions is what the run owes.
    snapshot["next_step"] = carried
    snapshot["stage_questions"] = [carried]
    return snapshot


def test_the_question_is_owed_even_when_the_plan_records_nothing():
    """The whole failure. The plan's input_needs is what the model writes, and a model that
    never recorded the need was a model that never had to ask."""
    needs = pending_input_needs(at_the_production_stage(), TASK)
    assert [n["id"] for n in needs] == ["stage:production:research_first"]
    assert "化学合成" in needs[0]["question"] or "Synthesis" in needs[0]["question"]


def test_it_carries_the_options_so_the_card_can_be_clicked():
    """A need with no options is a text box, and the batch's chemistry is already computed."""
    need = pending_input_needs(at_the_production_stage(), TASK)[0]
    assert len(need["options"]) == 3
    assert need["why_it_matters"].strip()
    assert need["question_kind"] == "decision"


def test_it_is_about_a_batch_so_a_new_batch_asks_again():
    """Answered once per set of candidates, not once per project. A second generation with
    different chemistry is a different question."""
    first = pending_input_needs(at_the_production_stage("research_first"), TASK)[0]
    second = pending_input_needs(at_the_production_stage("research_second"), TASK)[0]
    assert first["id"] != second["id"]


def asked(need_id, status):
    return {"id": "question_x", "title": "anything", "status": status,
            "payload": {"input_id": need_id}}


@pytest.mark.parametrize("status", ["pending", "answered"])
def test_a_card_already_up_or_already_answered_is_not_asked_again(status):
    snapshot = at_the_production_stage(questions=[asked("stage:production:research_first", status)])
    assert pending_input_needs(snapshot, TASK) == []


def test_a_new_batch_is_still_asked_after_the_last_one_was_answered():
    snapshot = at_the_production_stage(
        "research_second", questions=[asked("stage:production:research_first", "answered")])
    assert [n["id"] for n in pending_input_needs(snapshot, TASK)] == ["stage:production:research_second"]


def test_the_models_own_need_is_asked_first_and_not_duplicated():
    """Whatever the model recorded for this turn is what the turn was about; the stage
    question keeps until after it."""
    recorded = [{"id": "input_dosage", "question": "剂量范围？", "status": "open"}]
    ids = [n["id"] for n in pending_input_needs(at_the_production_stage(plan=recorded), TASK)]
    assert ids == ["input_dosage", "stage:production:research_first"]

    same = [{"id": "stage:production:research_first", "question": "路线？", "status": "open"}]
    ids = [n["id"] for n in pending_input_needs(at_the_production_stage(plan=same), TASK)]
    assert ids == ["stage:production:research_first"]


def test_a_stage_that_does_not_say_what_it_is_about_owes_nothing():
    """Opt-in, per stage. An id with only a stage key would be answered once per project and
    never again, which is wrong for screening -- that recurs with every batch, already puts a
    card up, and has its own rule against putting up three."""
    snapshot = at_the_production_stage()
    snapshot["next_step"].pop("asks_about")
    assert the_need_a_stage_implies(snapshot) is None
    assert pending_input_needs(snapshot, TASK) == []


def test_a_stage_behind_the_work_is_still_asked_about():
    """This used to be skipped, and the run that showed why reached its handoff with the
    route stage never entered. By then the question was behind the work -- and behind is
    exactly when it matters, because a document has gone out with the route unresolved. The
    need does not interrupt anything: it is asked at the end of the turn, after the work."""
    snapshot = at_the_production_stage(is_a_gap_behind_the_work=True)
    assert the_need_a_stage_implies(snapshot)["id"] == "stage:production:research_first"


def test_a_plan_belonging_to_another_task_owes_nothing():
    snapshot = at_the_production_stage()
    snapshot["plan"]["delivery_task_id"] = "task_other"
    assert pending_input_needs(snapshot, TASK) == []


def test_a_stage_with_no_question_owes_nothing():
    snapshot = at_the_production_stage()
    snapshot["next_step"]["needs_the_researcher"] = False
    assert the_need_a_stage_implies(snapshot) is None


def calls_to(function_name, source):
    return [node for node in ast.walk(source)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == function_name]


def test_the_turn_consults_this_before_it_calls_itself_finished():
    """Parsed, not grepped. Two places make the need bite: the check that decides a turn is
    complete, and the end-of-turn path that asks what the model did not. Both read it through
    pending_input_needs, so the need being owed is enough -- there is no third place to add."""
    loop = ast.parse((ROOT / "backend" / "studio" / "agent.py").read_text())
    consulted = calls_to("pending_input_needs", loop)
    assert len(consulted) >= 3, "the loop no longer reads the pending needs in every place it did"

    # One of them is inside a boolean that decides the turn is done, negated.
    negations = [node for node in ast.walk(loop)
                 if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)
                 and calls_to("pending_input_needs", node)]
    assert negations, "nothing refuses to finish a turn while an input need is open"


def test_the_card_keeps_the_id_the_run_owns_and_the_answer_is_found_by_it(tmp_path, monkeypatch):
    """The whole chain, through the real tool: the loop's own ask, the card it produces, the
    answer, and the guard that reads it.

    ask_researcher strips an input_id that is not in the plan, which is right for one the
    model invented and wrong for one the run owns -- that one is never in the plan, because
    the plan is what the model writes and the reason this exists is that the model can skip
    writing it. It was stripped, the card went up carrying no id, and the route guard would
    have gone on saying nobody had chosen after the researcher chose on that very card.
    """
    from runtime.studio_store import StudioStore
    from studio.pipeline import a_route_nobody_chose, the_route_is_the_researchers
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / "loop.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批打铜绿假单胞菌的抗菌肽。", "req", [])
    store.start(task["id"])

    step = at_the_production_stage()["next_step"]
    real = store.snapshot
    monkeypatch.setattr(store, "snapshot",
                        lambda *args, **kwargs: {**real(*args, **kwargs),
                                                 "next_step": step, "stage_questions": [step]}
                        if isinstance(real(*args, **kwargs), dict) else real(*args, **kwargs))

    tools = StudioTools(store, thread, task["id"])
    tools.call("update_research_plan", {"objective": "设计候选", "work_items": [],
                                        "required_outputs": ["generation", "evaluation"]})
    need = the_need_a_stage_implies(store.snapshot(thread))
    result = tools.call("ask_researcher", {
        "input_id": need["id"], "question": need["question"],
        "why_it_matters": need["why_it_matters"], "options": need["options"],
        "question_kind": need["question_kind"], "recommendation": need["recommendation"],
        "decision_context": "评估已保存，下一步是生产路线。"})

    assert not any("is not in the current plan" in note for note in result.get("auto_repaired") or []), \
        "the run's own id was thrown away as if the model had invented it"
    card = store.snapshot(thread)["questions"][-1]
    assert (card["payload"] or {}).get("input_id") == need["id"]
    assert [option["label"] for option in card["payload"]["options"]][:2] == ["化学合成", "重组表达（E. coli）"]

    store.submit(thread, "化学合成", "ans", [], question_id=card["id"])
    answered = store.snapshot(thread)
    assert the_route_is_the_researchers(answered) is True
    assert a_route_nobody_chose(answered, "chemical_synthesis") is None
    assert pending_input_needs(answered, task["id"]) == [], "asked once, not again"


@pytest.mark.parametrize("invented", ["input_something_the_model_made_up",
                                      "stage:production:a_different_batch"])
def test_an_id_the_run_does_not_own_is_still_stripped(tmp_path, monkeypatch, invented):
    """The rule that was there first, unchanged. An id the model wrote that is in no plan is
    stale, and the question is asked directly instead -- sending the refusal back cost a
    round-trip to be told to do what could just be done. Only the run's own id is exempt, and
    only for the batch it is about: the same stage over a different evaluation is a different
    question and not one this run owes.

    One workspace per id, because putting the same options up twice is its own refusal.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / "invented.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批打铜绿假单胞菌的抗菌肽。", "req", [])
    store.start(task["id"])

    step = at_the_production_stage()["next_step"]
    real = store.snapshot
    monkeypatch.setattr(store, "snapshot",
                        lambda *args, **kwargs: {**real(*args, **kwargs),
                                                 "next_step": step, "stage_questions": [step]}
                        if isinstance(real(*args, **kwargs), dict) else real(*args, **kwargs))

    tools = StudioTools(store, thread, task["id"])
    tools.call("update_research_plan", {"objective": "设计候选", "work_items": [],
                                        "required_outputs": ["generation", "evaluation"]})
    owed = the_need_a_stage_implies(store.snapshot(thread))
    result = tools.call("ask_researcher", {**{k: owed[k] for k in
        ("question", "why_it_matters", "options", "question_kind", "recommendation")},
        "input_id": invented, "decision_context": "评估已保存，下一步是生产路线。"})
    assert any("is not in the current plan" in note for note in result.get("auto_repaired") or [])
    assert (store.snapshot(thread)["questions"][-1]["payload"] or {}).get("input_id") is None


def test_a_question_from_a_stage_next_step_did_not_name_is_still_owed():
    """next_step names one thing, which is right for a card in the interface and wrong for
    deciding what the run owes. The run that showed it: a handoff was saved with the route
    stage never entered, formulation was also open and sorts earlier, so next_step named
    formulation and the route question -- computed, phrased, with its options -- was owed by
    nothing at all."""
    from studio.input_needs import the_needs_the_stages_imply

    snapshot = at_the_production_stage()
    route = snapshot["stage_questions"][0]
    snapshot["next_step"] = {"key": "formulation", "needs_the_researcher": False,
                             "name": "制剂方案", "is_a_gap_behind_the_work": True}
    assert [need["id"] for need in the_needs_the_stages_imply(snapshot)] == \
        ["stage:production:" + route["asks_about"]]
    assert [n["id"] for n in pending_input_needs(snapshot, TASK)] == \
        ["stage:production:" + route["asks_about"]]


def test_comparing_the_routes_does_not_complete_the_stage():
    """A live run called inspect_production_options, went green on 生产路线, and its handoff
    carried chemical_synthesis with the researcher never asked -- reported as 我不知道我哪儿给出
    的这个. Comparing is not choosing. A saved construct is different: that is the expression
    route, in DNA."""
    from studio.pipeline import stage_status

    def stage(snapshot, events=()):
        return next(row for row in stage_status(snapshot, list(events)) if row["key"] == "production")

    compared = [{"kind": "tool.completed",
                 "data": json.dumps({"name": "inspect_production_options"})}]
    assert not stage({"research_items": [{"kind": "evaluation"}]}, compared)["done"]
    assert stage({"research_items": [{"kind": "evaluation"}, {"kind": "construct"}]})["done"]


def evaluated(item_id="research_e1", **extra):
    """A snapshot whose real stage status puts the production route open and applicable."""
    return {"research_items": [{"id": item_id, "kind": "evaluation", "payload": {
        "summary": [{"candidate_id": "AMP-x-001", "length": 21, "net_charge_at_ph_7_4": 6.0}],
        "candidates": [{"candidate_id": "AMP-x-001", "dossier": {"candidate_dossier": {
            "candidate_chemistry": chemistry()}}}]}}], **extra}


def test_the_questions_come_from_the_real_stage_status():
    """Built from stage_status rather than a hand-set next_step, so the rule about which
    stages owe a question is the rule the server runs."""
    from studio.next_step import stage_questions
    from studio.pipeline import stage_status

    snapshot = evaluated()
    owed = stage_questions(snapshot, stage_status(snapshot))
    assert [(q["key"], q["asks_about"]) for q in owed] == [("production", "research_e1")]


def test_a_stage_that_is_done_owes_nothing():
    """A saved construct is the expression route in DNA, so the stage is settled and the
    question is not asked over it."""
    from studio.next_step import stage_questions
    from studio.pipeline import stage_status

    snapshot = evaluated()
    snapshot["research_items"].append({"id": "research_c1", "kind": "construct"})
    assert stage_questions(snapshot, stage_status(snapshot)) == []


def test_a_stage_the_request_does_not_call_for_owes_nothing():
    """Applicability is the researcher's scope. A brief they approved that promises no
    candidates puts the whole design arm out of scope, and an out-of-scope stage must not
    raise a card."""
    from studio.next_step import stage_questions
    from studio.pipeline import stage_status

    snapshot = evaluated()
    rows = stage_status(snapshot)
    for row in rows:
        if row["key"] == "production":
            row["applicable"] = False
    assert stage_questions(snapshot, rows) == []


def answered(response, item="research_e1"):
    return {"id": "q1", "title": "这几条的生产路线走化学合成还是重组表达？", "status": "answered",
            "response": response, "payload": {"input_id": "stage:production:" + item}}


def production_row(snapshot):
    from studio.pipeline import stage_status
    return next(row for row in stage_status(snapshot) if row["key"] == "production")


@pytest.mark.parametrize("said,shows", [("化学合成", "化学合成"),
                                        ("重组表达（E. coli）", "重组表达"),
                                        ("Chemical synthesis", "chemical synthesis"),
                                        ("Recombinant expression (E. coli)", "recombinant expression")])
def test_answering_the_card_releases_the_stage_and_says_what_it_owes(said, shows):
    """Not completes -- releases. An earlier version marked the stage done on the answer, and
    a run where the researcher chose 重组表达（E. coli） and picked 006+007 read 10/12 with no
    construct, no plasmid map and no document: 最后还是没有质粒图. A stage completes on the
    artifact it produces. The decision is what unblocks it, and the row says so."""
    row = production_row(evaluated(questions=[answered(said)]))
    assert not row["done"]
    assert shows in (row["open_because_zh"] + row["open_because_en"]).casefold() \
        or shows in row["open_because_zh"]
    assert "还差" in row["open_because_zh"] or "not built" in row["open_because_en"]


@pytest.mark.parametrize("artifact,shows", [("construct", "构建"), ("synthesis_order_form", "订购")])
def test_the_artifact_is_what_completes_it(artifact, shows):
    """What the route commits to: an expression construct, or an order specification."""
    snapshot = evaluated(questions=[answered("重组表达（E. coli）")])
    if artifact == "construct":
        snapshot["research_items"].append({"id": "research_c", "kind": "construct"})
        row = production_row(snapshot)
    else:
        from studio.pipeline import stage_status
        events = [{"kind": "tool.completed", "data": json.dumps({"name": "synthesis_order_form"})}]
        row = next(r for r in stage_status(snapshot, events) if r["key"] == "production")
    assert row["done"]
    assert shows in row["evidence_zh"]


def test_leaving_both_routes_open_is_not_a_route():
    """先不定，两条都留着 is a decision about the question, not a route. Nothing is released by
    it, so the row has nothing to owe. The card is not asked again either way -- an answered
    question is answered."""
    row = production_row(evaluated(questions=[answered("先不定，两条都留着")]))
    assert not row["done"] and not row["open_because_zh"]
    settled = at_the_production_stage(questions=[answered("先不定，两条都留着", "research_first")])
    assert pending_input_needs(settled, TASK) == []


def test_the_status_is_the_authority_not_the_text():
    """A card that is not answered does not complete the stage even if a route word is sitting
    in its record. What completes it is the researcher having answered, which is a status."""
    open_card = {**answered("化学合成"), "status": "pending"}
    row = production_row(evaluated(questions=[open_card]))
    assert not row["done"] and not row["open_because_zh"]


def test_another_question_answered_with_a_route_word_is_not_the_route_card():
    """A screening reply that mentions synthesis is not a production decision. The id is what
    distinguishes them, and it is the orchestrator's own rather than one the model wrote."""
    elsewhere = {**answered("按化学合成的成本来筛"), "payload": {"input_id": "input_screening_gate"}}
    row = production_row(evaluated(questions=[elsewhere]))
    assert not row["done"] and not row["open_because_zh"]


def said(*messages):
    return [{"role": "user", "text": text} for text in messages]


def test_the_model_asking_the_route_question_also_releases_the_stage():
    """It read only the card the run owns, and the model asks this question too. Their answer
    counts wherever they gave it."""
    row = production_row(evaluated(messages=said("重组表达优先")))
    assert "重组表达" in row["open_because_zh"]


def test_the_later_word_is_the_one_that_holds():
    """我现在不要化学合成我要重组 is a researcher changing their mind, and a run that read the
    first thing they said would record the route they had just rejected."""
    snapshot = evaluated(messages=said("先走化学合成", "我现在不要化学合成我要重组表达"))
    assert "重组表达" in production_row(snapshot)["open_because_zh"]


def test_the_card_the_run_owns_still_outranks_a_passing_mention():
    """An answered card is a decision; a sentence is where one can also be found. The card
    is read first so a later aside cannot quietly move a route they clicked."""
    snapshot = evaluated(questions=[answered("化学合成")], messages=said("重组表达听起来也行"))
    assert "化学合成" in production_row(snapshot)["open_because_zh"]


def test_the_model_asking_about_a_route_without_an_answer_completes_nothing():
    assert not production_row(evaluated(messages=[{"role": "assistant", "text": "建议走重组表达"}]))["done"]


@pytest.mark.parametrize("sentence,settles_on", [
    ("重组表达优先", "重组表达"),
    ("先走化学合成", "化学合成"),
    # Both routes in one sentence. Taking the first marker found recorded the one they had
    # just rejected, which is the opposite of what they said.
    ("我现在不要化学合成我要重组表达", "重组表达"),
    ("不走重组，直接化学合成", "化学合成"),
    ("go recombinant, not chemical synthesis", "recombinant expression"),
    # Refused and nothing put in its place is not a route.
    ("别做重组表达", ""),
    ("不要化学合成", ""),
    ("都不确定", ""),
])
def test_what_a_sentence_settles_on(sentence, settles_on):
    from studio.pipeline import _route_named_in

    assert _route_named_in(sentence) == settles_on


@pytest.mark.parametrize("sentence,settles_on", [
    # Two routes, neither refused, is someone ordering them. The one they mean is in front.
    ("先化学合成，后面再做重组表达", "化学合成"),
    ("重组表达优先，化学合成备选", "重组表达"),
])
def test_naming_two_routes_without_refusing_either_is_an_order(sentence, settles_on):
    from studio.pipeline import _route_named_in

    assert _route_named_in(sentence) == settles_on
