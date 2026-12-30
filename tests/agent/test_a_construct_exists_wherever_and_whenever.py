"""A construct that was built two turns ago is still a construct.

The run: the researcher chose recombinant expression, the turn designed the insert and opened
its plasmid map, and the .gb attachment AMP-0b92d9-013.ecoli-lic.designed.gb sat on file with
its map view. Two turns later the delivery check failed the turn for

    promised outputs not saved: interactive_map

which it had already produced. The same turn was being told 下一步：制剂方案 while
review_formulation was withheld, because the menu's on-file check looked for a research item
of kind "construct" -- which design_expression_insert never writes -- so the approved round
could never complete. Failed for missing what it had built, while forbidden to make what it
was told to make.

Three readers, three answers, all written from one true sentence that was applied to one
branch each time. They ask the shipped predicate now.
"""
from studio.agent import missing_declared_outputs
from studio.pipeline import (a_construct_exists, outputs_on_the_menu, stage_status,
                             the_approved_round_is_delivered, tools_for_this_turn)

BUILT = "file_designed"
EARLIER, NOW = "task_earlier", "task_now"


def a_run_that_built_its_construct(when=EARLIER):
    """An insert designed and mapped, the way design_expression_insert leaves it."""
    return {
        "attachments": [{"id": BUILT, "name": "AMP-0b92d9-013.ecoli-lic.designed.gb",
                         "payload": {"expression_design_provenance":
                                     {"candidate_id": "AMP-0b92d9-013"}}}],
        "map_views": [{"task_id": when, "attachment_id": BUILT}],
        # The call that built it is what dates it. A map view is not a construct: a run
        # designed its insert on one turn and opened the map on the next, every view carried
        # the later turn's id, and the construct read as made by the turn that was asking.
        "activity": [{"kind": "tool.completed", "task_id": when,
                      "data": {"name": "design_expression_insert"}}],
        "research_items": [{"kind": "generation", "task_id": EARLIER},
                           {"kind": "evaluation", "task_id": EARLIER}],
        "questions": [{"status": "answered", "response": "重组表达（E. coli）",
                       "payload": {"input_id": "stage:production:x",
                                   "options": [{"label": "重组表达（E. coli）"}],
                                   "design_brief": {"deliverables": ["candidates", "evaluation",
                                                                     "interactive_map"]}}}],
        "messages": [{"role": "user", "text": "走 E. coli 重组表达"}],
        "decisions": [], "artifacts": [],
        "plan": {"delivery_task_id": NOW,
                 "required_outputs": ["generation", "evaluation", "interactive_map"]},
        "deliveries": [],
    }


def test_a_designed_insert_is_a_construct():
    assert a_construct_exists(a_run_that_built_its_construct()) is True


def test_a_thread_with_nothing_built_has_no_construct():
    bare = a_run_that_built_its_construct()
    bare["attachments"], bare["map_views"] = [], []
    assert a_construct_exists(bare) is False


def test_the_delivery_check_does_not_ask_for_it_again():
    """The line that failed the live turn: the map was made on an earlier task, and only a map
    made by the DELIVERING task counted."""
    assert "interactive_map" not in missing_declared_outputs(a_run_that_built_its_construct())


def test_the_approved_round_counts_a_construct_built_earlier():
    """And so the menu opens. This is the half that kept review_formulation withheld for the
    rest of the thread while the stage tracker asked for a formulation every turn."""
    run = a_run_that_built_its_construct()
    approved = {"generation", "evaluation", "interactive_map"}
    assert the_approved_round_is_delivered(run, approved, not_by_task=NOW) is True
    _, withheld = tools_for_this_turn(["review_formulation", "assemble_research_report"],
                                      outputs_on_the_menu(run, NOW))
    assert "review_formulation" not in withheld


def test_a_round_still_cannot_be_the_evidence_that_it_is_over():
    """The same-turn rule survives: a construct this turn just built does not complete the
    round that released it."""
    run = a_run_that_built_its_construct(when=NOW)
    assert a_construct_exists(run, not_by_task=NOW) is False
    assert a_construct_exists(run) is True


def test_a_map_opened_later_does_not_redate_the_construct():
    """The regression this dating was changed for. design_expression_insert ran on one turn
    and open_sequence_map on the next, so every map view carried the later turn's id. The
    construct read as made by the turn that was asking, the approved round never completed,
    the report tools stayed withheld and the run finished with no document."""
    run = a_run_that_built_its_construct(when=EARLIER)
    run["map_views"] = [{"task_id": NOW, "attachment_id": BUILT}]   # the map was opened now
    assert a_construct_exists(run, not_by_task=NOW) is True, (
        "the insert was designed on the earlier turn; opening its map does not rebuild it")


def test_the_stage_tracker_and_the_delivery_check_agree():
    """They are the two readings that came apart. Whenever one says the construct is there the
    other must not be asking for it."""
    run = a_run_that_built_its_construct()
    rows = {row["key"]: row for row in stage_status(run)}
    assert rows["production"]["done"]
    assert "interactive_map" not in missing_declared_outputs(run)


# --- A stage the run cannot enter is not announced as what comes next ------------------

def test_a_stage_whose_tool_is_withheld_is_not_announced():
    """接下来是「制剂方案」 went out on ten consecutive turns while review_formulation was
    withheld from every one of those menus. The software asked for a step and forbade it in
    the same breath, and the researcher read the flow as 非常混乱不清晰."""
    from studio.agent import _the_turn_could_have_done
    scoped = a_run_that_built_its_construct()
    scoped["questions"][0]["payload"]["design_brief"]["deliverables"] = ["candidates", "evaluation"]
    scoped["research_items"] = [{"kind": "generation", "task_id": EARLIER}]
    scoped["attachments"], scoped["map_views"] = [], []
    step = {"key": "formulation", "closed_by": ["review_formulation"]}
    assert _the_turn_could_have_done(scoped, NOW, step) is False


def test_a_stage_it_may_do_is_still_announced():
    from studio.agent import _the_turn_could_have_done
    step = {"key": "formulation", "closed_by": ["review_formulation"]}
    assert _the_turn_could_have_done(a_run_that_built_its_construct(), NOW, step) is True


def test_a_stage_with_no_tool_of_its_own_is_always_available():
    """The use environment is a discussion, not an act. Nothing withholds it."""
    from studio.agent import _the_turn_could_have_done
    assert _the_turn_could_have_done(a_run_that_built_its_construct(), NOW,
                                     {"key": "environment", "closed_by": []}) is True


def test_an_unscoped_thread_puts_nothing_out_of_reach():
    from studio.agent import _the_turn_could_have_done
    bare = {"questions": [], "research_items": [], "messages": [], "decisions": [],
            "artifacts": [], "attachments": [], "map_views": []}
    assert _the_turn_could_have_done(bare, NOW, {"key": "formulation",
                                                 "closed_by": ["review_formulation"]}) is True


def test_the_plan_claim_check_counts_a_designed_insert_too(tmp_path):
    """The fourth reader, found on the production server.

    A turn designed the insert, opened its map and saved the handoff, then marked a work item
    titled 确定 formulation/construct review 的候选子集 completed. This check read "construct" in
    kinds -- which design_expression_insert never writes -- decided the claim was unbacked, and
    rewrote the item back to in_progress. The end-of-turn check then failed the turn for having
    an in_progress item. Seven update_research_plan calls in that turn, trying to escape a loop
    between two guards, and the turn was failed with every artifact on file.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "走大肠杆菌重组表达", "request-id", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])

    # Everything else the claim check knows about is on file, so the construct is the only
    # output a claim can be unbacked by. Otherwise the formulation branch answers first and
    # the test passes whatever the construct branch does.
    snapshot = {
        "research_items": [{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
        "artifacts": [{"id": "doc", "title": "Handoff"}],
        "attachments": [{"id": BUILT, "name": "AMP-b2bb57-003.ecoli-lic.designed.gb",
                         "payload": {"expression_design_provenance":
                                     {"candidate_id": "AMP-b2bb57-003"}}}],
        "map_views": [{"task_id": EARLIER, "attachment_id": BUILT}],
    }
    work = [{"id": "w1", "title": "确定 construct review 的候选子集",
             "status": "completed", "note": "构建图已保存"}]
    assert tools._claims_without_a_saved_record(snapshot, "", work) is None, (
        "a designed insert on an attachment is a construct, so the claim is backed")

    # And with no construct anywhere, the check still does its job.
    without = {**snapshot, "attachments": [], "map_views": []}
    claim = tools._claims_without_a_saved_record(without, "", work)
    assert claim and claim["output"] == "interactive_map"


def test_an_imported_empty_vector_is_not_a_construct():
    """The two guards disagreed about the same file.

    `handoff.py` requires role `candidate_construct` before it treats linked DNA as a
    candidate's; this gate took any sequence at all. So a run that imported pET-28a,
    linked it to a construct item and never inserted a peptide had its production stage
    marked done -- on DNA the report itself prints as "Backbone/reference DNA; not the
    assembled AMP construct".
    """
    backbone = {"research_items": [{"kind": "construct", "has_sequence": True,
                                    "sequence_role": "backbone_reference"}]}
    assert a_construct_exists(backbone) is False

    inserted = {"research_items": [{"kind": "construct", "has_sequence": True,
                                    "sequence_role": "candidate_construct"}]}
    assert a_construct_exists(inserted) is True

    # `unconfirmed` was left counting at first, as the role a researcher simply had not
    # classified yet. That was wrong, and the role's own message says why: "File role is
    # unconfirmed; importing DNA does not identify it as an AMP construct". It is what a
    # GenBank the RESEARCHER uploads gets -- usually their empty vector -- so excluding
    # only backbone_reference still closed the stage on DNA the software had just said it
    # could not identify.
    unconfirmed = {"research_items": [{"kind": "construct", "has_sequence": True,
                                       "sequence_role": "unconfirmed"}]}
    assert a_construct_exists(unconfirmed) is False

    # An item carrying no role at all is left alone. Every construct item with a sequence
    # in real data has one, so that shape is a fixture rather than a way in.
    unrecorded = {"research_items": [{"kind": "construct", "has_sequence": True}]}
    assert a_construct_exists(unrecorded) is True


def test_a_designed_insert_still_counts_when_the_backbone_is_also_linked():
    """design_expression_insert saves its plasmid as an attachment, not a construct item.
    Excluding the backbone must not take the designed insert with it."""
    snapshot = {"research_items": [{"kind": "construct", "has_sequence": True,
                                    "sequence_role": "backbone_reference"}],
                "attachments": [{"id": "file_1", "payload": {"reference_source": "addgene"}},
                                {"id": "file_2", "payload": {
                                    "expression_design_provenance": {"candidate_id": "AMP-1"}}}]}
    assert a_construct_exists(snapshot) is True
