"""A handoff must not tell a bench which production route to take on the model's authority.

The other half of 化学合成还是重组这个问题呢. The question being owed makes the card go up;
this stops the same turn writing a route into the document before anyone answers. A
researcher read 交接里已记录生产路线：化学合成 in a saved handoff, having never been asked,
and replied 我现在不要化学合成我要重组.

It is a repair, not a refusal. The document carries the candidates, the evidence and the
proposed experiments, and failing the save over one enum field would take all of it -- the
same mistake as the gate that killed a finished turn over a card it could not put up. So the
field becomes undecided, which is what the state supports, and the note says why.

The two ways the route can be the researcher's are both read from them, never from the model:
they answered the route card, or they named a route in their own message. A decided route
with neither is the model deciding.
"""
from runtime.studio_store import StudioStore
from studio.pipeline import DECIDED_ROUTES, a_route_nobody_chose, the_route_is_the_researchers
from studio.tools import StudioTools

HANDOFF = {"candidate_ids": [], "molecular_form": "Purchased linear peptide",
           "production_route": "chemical_synthesis", "formulation": "Saline solution",
           "experiments": [{"question": "Does the preservative change the readout?",
                            "comparison": "With and without preservative",
                            "controls": ["Preservative only"], "readout": "MIC",
                            "interpretation": "Interference is not degradation."}]}


def workspace(tmp_path, said="Design candidates for P. aeruginosa."):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, said, "request-id", [])
    store.start(task["id"])
    return store, thread, StudioTools(store, thread, task["id"])


def answered_the_route_card(item="research_one", response="化学合成"):
    return {"questions": [{"id": "q1", "title": "这几条的生产路线走化学合成还是重组表达？",
                           "status": "answered", "response": response,
                           "payload": {"input_id": "stage:production:" + item}}]}


def said(text, role="user"):
    return {"messages": [{"role": role, "text": text}]}


def test_a_route_with_nobody_asked_is_not_the_researchers():
    assert the_route_is_the_researchers({}) is False
    assert a_route_nobody_chose({}, "chemical_synthesis")


def test_every_route_the_schema_offers_except_undecided_is_covered():
    """The report was about synthesis, and expression decided for them is the same failure.

    Read off the tool schema rather than off DECIDED_ROUTES, because a test that iterates the
    constant it is checking shrinks whenever the constant does -- which is how the first
    version of this passed with only chemical_synthesis in the set.
    """
    offered = set(_route_enum())
    assert offered, "the handoff schema no longer declares a production_route enum"
    assert "undecided" in offered
    assert DECIDED_ROUTES == offered - {"undecided"}
    for route in offered - {"undecided"}:
        assert a_route_nobody_chose({}, route), route


def _route_enum():
    """The enum the handoff schema declares, read out of the tool definitions."""
    import json
    import pathlib as _pathlib
    source = (_pathlib.Path(__file__).resolve().parents[2]
              / "backend" / "studio" / "tools.py").read_text()
    line = next(l for l in source.splitlines() if '"production_route"' in l and '"enum"' in l)
    return json.loads(line[line.index('"enum"') + len('"enum"') + 1:line.rindex("]") + 1])


def test_undecided_is_left_alone():
    assert a_route_nobody_chose({}, "undecided") is None
    assert a_route_nobody_chose({}, "") is None
    assert a_route_nobody_chose({}, None) is None


def test_answering_the_route_card_makes_it_theirs():
    assert the_route_is_the_researchers(answered_the_route_card()) is True
    assert a_route_nobody_chose(answered_the_route_card(), "chemical_synthesis") is None


def test_a_card_still_open_does_not_make_it_theirs():
    """Pending is not answered. A run that put the card up and wrote the route in the same
    turn has still decided for them."""
    open_card = answered_the_route_card()
    open_card["questions"][0]["status"] = "pending"
    assert the_route_is_the_researchers(open_card) is False


def test_some_other_question_they_answered_does_not_make_it_theirs():
    """A screening threshold is not a production route. The id is what distinguishes them,
    and it is the orchestrator's own, not one the model wrote."""
    other = answered_the_route_card()
    other["questions"][0]["payload"]["input_id"] = "input_screening_gate"
    assert the_route_is_the_researchers(other) is False


def test_naming_a_route_in_their_own_message_makes_it_theirs():
    for phrase in ("这批就走化学合成", "我现在不要化学合成我要重组表达",
                   "想在大肠杆菌里表达，不外包合成", "go with recombinant expression",
                   "solid-phase is fine for these"):
        assert the_route_is_the_researchers(said(phrase)) is True, phrase


def test_the_model_saying_it_does_not_make_it_theirs():
    """The whole failure was the model's own prose settling the route. Only the researcher's
    messages count."""
    assert the_route_is_the_researchers(said("建议走化学合成", role="assistant")) is False
    assert a_route_nobody_chose(said("建议走化学合成", role="assistant"), "chemical_synthesis")


def test_an_ordinary_use_of_the_word_expression_is_not_a_route():
    """表达量 and 表达水平 are ordinary words in this field. Matching them would let a route
    the model chose pass as one the researcher named, which is the failure being guarded."""
    for phrase in ("我们想看看表达量有多高", "关注的是表达水平", "which expression level matters"):
        assert the_route_is_the_researchers(said(phrase)) is False, phrase


def test_the_document_still_saves_and_says_what_it_changed(tmp_path):
    """A repair, not a refusal: the report exists, the route reads undecided, and the note is
    on the result where the model will read it."""
    store, thread, tools = workspace(tmp_path)
    result = tools.call("assemble_research_report", {
        "title": "Plan", "sections": [{"heading": "Scope", "content": "Proposed work."}],
        "handoff": dict(HANDOFF)})
    assert result.get("artifact_id")
    saved = next(d for d in reversed(store.snapshot(thread)["deliveries"]) if d.get("handoff_proposal"))
    assert saved["handoff_proposal"]["production_route"] == "undecided"
    assert any("undecided" in note for note in result.get("auto_repaired") or [])
    # And nothing else in the handoff was touched.
    assert saved["handoff_proposal"]["experiments"] == HANDOFF["experiments"]


def test_a_route_they_named_reaches_the_document(tmp_path):
    store, thread, tools = workspace(tmp_path, "Design candidates. 这批就走化学合成，不做重组。")
    tools.call("assemble_research_report", {
        "title": "Plan", "sections": [{"heading": "Scope", "content": "Proposed work."}],
        "handoff": dict(HANDOFF)})
    saved = next(d for d in reversed(store.snapshot(thread)["deliveries"]) if d.get("handoff_proposal"))
    assert saved["handoff_proposal"]["production_route"] == "chemical_synthesis"
