"""The handoff's production_route is the model's proposal, not the researcher's decision.

A live run on 2026-09-29 saved its report at 07:25:51 with production_route
chemical_synthesis. The researcher had not mentioned production at all; their first
word on it came at 07:29:34 and was 我现在不要化学合成我要重组. In between, the
progress panel told them 交接里已记录生产路线：化学合成 -- 记录 claiming a decision
nobody had made, so taking it back read as arguing with their own handoff.

handoff.py already has this right in its own check: 已提出制备路线；采用与否以研究者
决定为准, owner researcher. The stage said the opposite about the same field.
"""
import json

import pytest

from studio.pipeline import stage_status


def base(**over):
    snapshot = {"research_items": [{"kind": "evaluation"}, {"kind": "generation"}],
                "plan": {"objective": "耐碳青霉烯鲍曼不动杆菌首轮设计"},
                "artifacts": [{"id": "artifact_1"}], "sources": [],
                "deliveries": [], "attachments": []}
    return {**snapshot, **over}


def delivery(route, artifact="artifact_1"):
    return {"key": "new:报告", "status": "saved", "artifact_id": artifact,
            "handoff_proposal": {"production_route": route}}


def production(snapshot, events=()):
    return next(row for row in stage_status(snapshot, list(events)) if row["key"] == "production")


def test_the_stage_says_proposed_not_recorded():
    """The incident, and the half of it that was still wrong.

    It must not call a proposal a decision -- that was the incident and that part holds.
    But it used to COUNT the proposal, closing the stage on a sentence in a document. The
    reason given was a researcher who buys the peptide and so will never have a plasmid or
    an order form, which is why the old names map carried "purchased". production_route has
    no such value: it is chemical_synthesis, recombinant_expression, cell_free_expression,
    both or undecided, and every one of them commits to something this software produces.
    A real thread proposed recombinant expression, designed no insert, wrote no order form,
    and read Production route, done.
    """
    row = production(base(deliveries=[delivery("chemical_synthesis")]))
    assert not row["done"], "a proposal with nothing built is not a delivered route"
    assert "提出" in row["open_because_zh"] and "记录" not in row["open_because_zh"]
    assert "proposes" in row["open_because_en"]
    # The route still reaches the panel, which is what this field was for.
    assert "化学合成" in row["open_because_zh"]
    # And it says what is missing, rather than leaving the stage silently open.
    assert "合成订购规格" in row["open_because_zh"]
    assert "order specification" in row["open_because_en"]


def test_it_says_whose_call_it_is():
    row = production(base(deliveries=[delivery("chemical_synthesis")]))
    assert "由你决定" in row["open_because_zh"]
    assert "yours to adopt" in row["open_because_en"]


def test_the_artifact_closes_it_and_the_proposal_only_names_the_route():
    """With the insert built and the handoff agreeing, the stage is done -- and it is the
    attachment that did it, not the sentence. A route the saved work contradicts never
    reaches this branch, because the proposal is filtered against the designed inserts."""
    row = production(base(deliveries=[delivery("recombinant_expression")],
                          attachments=[designed()]))
    assert row["done"] and "重组表达" in row["evidence_zh"]


def test_a_superseded_proposal_does_not_stay_on_the_stage():
    """Reading every delivery at once listed a rejected route beside the current one and
    kept it there for the rest of the thread. Only the newest handoff speaks."""
    row = production(base(deliveries=[delivery("chemical_synthesis", "artifact_1"),
                                      delivery("recombinant_expression", "artifact_2")],
                          artifacts=[{"id": "artifact_1"}, {"id": "artifact_2"}]))
    assert "重组表达" in row["open_because_zh"]
    assert "化学合成" not in row["open_because_zh"], "the researcher had already moved off this one"


def designed(candidate="AMP-bbb90b-007"):
    """A saved expression insert: the attachment the designer writes, with the provenance
    naming the candidate it was built for. This is the structural evidence, not the chat."""
    return {"id": "file_1", "payload": {"expression_design_provenance": {"candidate_id": candidate}}}


def test_a_route_the_saved_work_contradicts_is_not_this_research_s_route():
    """The incident, one step later. The handoff proposed synthesis, the researcher said
    我现在不要化学合成我要重组, and three in-frame His6-SUMO-TEV inserts were designed and
    saved -- and the stage went on naming synthesis to them."""
    row = production(base(deliveries=[delivery("chemical_synthesis")],
                          attachments=[designed()]))
    assert not row["done"], "designed expression DNA says the research left synthesis behind"
    assert "化学合成" not in (row["evidence_zh"] or "")


def test_staleness_alone_does_not_silence_a_route_the_work_agrees_with():
    """Every document on a thread goes stale the moment any decision option is chosen, and
    a saved revision does not clear it -- only the researcher's own review does. Reading
    staleness as "this route is wrong" silenced the route for the rest of every thread,
    including one whose handoff proposed exactly what the researcher had chosen."""
    row = production(base(deliveries=[delivery("recombinant_expression")],
                          artifacts=[{"id": "artifact_1", "stale": 1}],
                          attachments=[designed()]))
    assert row["done"] and "重组表达" in row["evidence_zh"]


def test_undecided_is_not_a_route():
    assert not production(base(deliveries=[delivery("undecided")]))["done"]
    assert not production(base(deliveries=[delivery("")]))["done"]


def test_a_drawn_construct_still_outranks_the_proposal():
    """Building the thing is stronger evidence than proposing a route for it, and the
    researcher who reached that point chose it themselves."""
    row = production(base(research_items=[{"kind": "evaluation"}, {"kind": "construct"}],
                          deliveries=[delivery("chemical_synthesis")]))
    assert row["done"] and "构建" in row["evidence_zh"]


def test_a_revised_handoff_brings_its_route_straight_back():
    """The reason the silence is a gap and not a route the tool threw away: revising the
    handoff delivers again, and the newest delivery is the one read."""
    revised = base(deliveries=[delivery("chemical_synthesis", "artifact_1"),
                               delivery("recombinant_expression", "artifact_1")],
                   attachments=[designed()])
    row = production(revised)
    assert row["done"] and "重组表达" in row["evidence_zh"]


def test_the_gap_is_quiet_rather_than_wrong():
    """While the handoff is behind, the stage says nothing about the route -- it does not
    say the old one, and it does not invent the new one from the constructs it can see."""
    row = production(base(deliveries=[delivery("chemical_synthesis")], attachments=[designed()]))
    assert not row["done"]
    assert "化学合成" not in (row["evidence_zh"] or "") and "重组表达" not in (row["evidence_zh"] or "")


# --- The handoff that never caught up -------------------------------------------------

from studio.pipeline import a_handoff_naming_a_route_the_work_left_behind as behind_the_work


def thread(route, constructs=1, **over):
    return {"attachments": [designed(f"AMP-bbb90b-{n:03d}") for n in range(constructs)],
            "deliveries": [{"handoff_proposal": {"production_route": route}}], **over}


def test_a_synthesis_handoff_with_expression_constructs_on_file_is_behind():
    """The reported incident, after the restart was ruled out. The turn finished, the
    constructs were saved, and the handoff still read 这一步建议走化学合成，不先上质粒 …
    本次问题也没有要求表达构建 -- on a thread holding three of them."""
    note = behind_the_work(thread("chemical_synthesis", constructs=3))
    assert note and "chemical_synthesis" in note
    assert "3 designed expression construct" in note


def test_it_does_not_decide_which_way_out_is_right():
    """A construct can be a comparison that was considered and set aside. Both ways out
    improve the document, and neither is the tool's to assume."""
    note = behind_the_work(thread("chemical_synthesis"))
    assert "revise the production-route section" in note
    assert "considered and set aside" in note


def test_a_handoff_that_agrees_with_the_constructs_says_nothing():
    for route in ("recombinant_expression", "cell_free_expression", "both"):
        assert behind_the_work(thread(route)) is None


def test_two_route_handoff_is_expressible_in_the_tool_schema():
    from studio.tools import HANDOFF
    assert "both" in HANDOFF["properties"]["production_route"]["enum"]


def test_without_designed_dna_there_is_no_evidence_and_no_note():
    """A reference backbone read for discussion is not a construct for a candidate; only
    the designer's own provenance counts, which is the same line handoff.py draws."""
    assert behind_the_work(thread("chemical_synthesis", constructs=0)) is None
    plain_backbone = {"attachments": [{"payload": {}}],
                      "deliveries": [{"handoff_proposal": {"production_route": "chemical_synthesis"}}]}
    assert behind_the_work(plain_backbone) is None


def test_an_undecided_or_absent_route_is_not_a_contradiction():
    assert behind_the_work(thread("undecided")) is None
    assert behind_the_work(thread("")) is None
    assert behind_the_work({"attachments": [designed()], "deliveries": []}) is None


def test_only_the_newest_handoff_is_judged():
    """A superseded synthesis proposal followed by a corrected one is not a contradiction;
    the note would otherwise never clear after the document was fixed."""
    corrected = {"attachments": [designed()],
                 "deliveries": [{"handoff_proposal": {"production_route": "chemical_synthesis"}},
                                {"handoff_proposal": {"production_route": "recombinant_expression"}}]}
    assert behind_the_work(corrected) is None
