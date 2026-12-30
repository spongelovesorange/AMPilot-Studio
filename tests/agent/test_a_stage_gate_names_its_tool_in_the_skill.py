"""A tool a stage gate depends on has to be named where the agent reads.

design_expression_insert shipped working and went unused: no skill mentioned it, and
one line told the agent outright that "the available tools ... do not automatically
assemble a new DNA sequence from a peptide". A run asked for a recombinant route and
got a concept drawing. synthesis_order_form had the quieter half of the same problem --
it is the only tool that closes the production stage for chemical synthesis, and the
skill described making a construct preview and nothing else.

Reachable from the dispatcher is not reachable. This pins the tools the pipeline's own
gates key off, so the next one cannot go dead the same way.
"""
import pathlib

SKILLS = pathlib.Path(__file__).resolve().parents[2] / "backend" / "studio" / "skills"
PIPELINE = pathlib.Path(__file__).resolve().parents[2] / "backend" / "studio" / "pipeline.py"


def skill_text():
    return "\n".join(path.read_text() for path in SKILLS.rglob("*.md"))


def test_every_tool_a_production_gate_keys_off_is_named_in_a_skill():
    text, source = skill_text(), PIPELINE.read_text()
    for tool in ("synthesis_order_form", "design_expression_insert", "inspect_production_options"):
        assert tool in source or tool == "inspect_production_options", f"{tool} no longer gates anything; update this test"
        assert tool in text, f"the production stage turns on {tool} and no skill names it"


def test_no_skill_tells_the_agent_the_construct_tool_does_not_exist():
    text = skill_text().lower()
    for denial in ("do not automatically assemble a new dna sequence",
                   "cannot assemble a new dna sequence",
                   "no tool assembles"):
        assert denial not in text, f"a skill still denies a capability that ships: {denial!r}"


def test_the_production_stage_never_closes_on_a_sentence():
    """Synthetic completion: marking a step verified when nothing was built.

    pipeline.py states the rule itself -- a stage completes on the artifact it produces,
    not on a decision and not on a tool having been called -- and thirty lines later closed
    the production stage on the route named in the handoff document. A real thread proposed
    recombinant expression, designed no insert, wrote no order form, and showed Production
    route, done. What the researcher had was a sentence.
    """
    from studio.pipeline import stage_status

    def production(**over):
        snapshot = {"research_items": [{"kind": "evaluation"}, {"kind": "generation"}],
                    "plan": {"objective": "x"}, "artifacts": [{"id": "artifact_1"}],
                    "sources": [], "deliveries": [], "attachments": [], **over}
        return next(r for r in stage_status(snapshot, []) if r["key"] == "production")

    def handoff(route):
        return [{"key": "new:report", "status": "saved", "artifact_id": "artifact_1",
                 "handoff_proposal": {"production_route": route}}]

    for route in ("chemical_synthesis", "recombinant_expression", "cell_free_expression", "both"):
        row = production(deliveries=handoff(route))
        assert not row["done"], f"{route} was proposed and nothing was built"
        assert row["open_because_zh"], "and the stage says so rather than going quiet"

    # The artifact closes it, which is the whole point of the rule.
    built = production(deliveries=handoff("recombinant_expression"),
                       attachments=[{"id": "file_1", "payload": {
                           "expression_design_provenance": {"candidate_id": "AMP-1"}}}])
    assert built["done"]


def test_the_chat_line_counts_the_same_stages_the_panel_does():
    """Two consumers, one quantity.

    ResearchOverview.vue renders finished/applicable.length, leaving out a stage this
    research does not need -- which is what the third state is for. progress_line, the one
    sentence published into chat, divided by all twelve and listed not-applicable stages
    among the missing. A literature-only request that had been fully answered read
    已完成 3/12 个阶段，还差：…，另有 4 项 beside a panel showing 3/11.
    """
    from studio.pipeline import progress_line, stage_status

    snapshot = {"research_items": [], "plan": {"objective": "文献综述"},
                "artifacts": [{"id": "a1"}], "sources": [{"id": "s1"}],
                "deliveries": [], "attachments": [], "questions": [], "decisions": []}
    rows = stage_status(snapshot, [])
    applicable = [row for row in rows if row.get("applicable", True)]
    assert len(applicable) < len(rows), "this fixture needs a not-applicable stage to be a test"

    line = progress_line(rows, chinese=False)
    assert f"of {len(applicable)} stages" in line
    assert f"of {len(rows)} stages" not in line
    for row in rows:
        if not row.get("applicable", True):
            assert row["name_en"] not in line, "a stage out of scope is not outstanding"


def test_the_skill_names_what_actually_holds_trial_outcomes():
    """The corpus paragraph said registrations are not outcomes and stopped there.

    clinical_precedent is the only in-vivo prior this software has -- 575 curated trials with
    the phase reached, how each ended and why it stopped -- and no skill, system message or
    next_step named it, while the same paragraph routed trial questions to
    search_evidence(collection="knowledge"), whose own results are stamped "registration or
    planned endpoints do not establish completed results". Across every real database the
    tool ran 13 times against 16 trial-aimed corpus searches, so about half of that
    retrieval went to the path that cannot answer it.
    """
    skill = (SKILLS / "ampilot-research" / "SKILL.md").read_text(encoding="utf-8")
    assert "clinical_precedent" in skill
    paragraph = next(block for block in skill.split("\n")
                     if "Trial registrations are not trial outcomes" in block)
    assert "clinical_precedent" in paragraph, "named where the agent is told registrations fall short"


def test_the_production_stage_offers_no_tool_that_cannot_close_it():
    """The turn was told to call a tool whose normal result changes nothing.

    preview_construct sat in produced_by, so next_step put it in closed_by and the turn's
    instruction read "call design_expression_insert or preview_construct and save the
    result". A concept-only call -- the usual one, 42 of them in real research -- saves a
    construct item with sequence_record None, so has_sequence is False, a_construct_exists
    rejects it, and the stage stays owed with the same instruction reissued next turn.

    produced_by is advice about which tool to reach for. The gate still judges the artifact,
    so a preview that does carry checksummed DNA closes the stage exactly as before.
    """
    from studio.pipeline import STAGES, a_construct_exists
    from studio.next_step import _the_calls_that_close

    production = next(stage for stage in STAGES if stage.key == "production")
    assert "preview_construct" not in production.produced_by

    for route, expected in (("化学合成，外包订肽", "synthesis_order_form"),
                            ("走重组表达", "design_expression_insert")):
        snapshot = {"messages": [], "decisions": [], "research_items": [], "plan": {},
                    "questions": [{"status": "answered", "response": route,
                                   "payload": {"input_id": "stage:production:route"}}]}
        offered = _the_calls_that_close(
            {"key": "production", "produced_by": production.produced_by}, snapshot)
        assert offered == [expected], f"{route} should be offered only {expected}"

    # The gate is unchanged: DNA closes it, a concept does not.
    assert a_construct_exists({"research_items": [
        {"kind": "construct", "has_sequence": True, "sequence_role": "candidate_construct"}]}) is True
    assert a_construct_exists({"research_items": [
        {"kind": "construct", "has_sequence": False}]}) is False


def test_a_stage_this_request_does_not_need_is_not_a_gap_behind_its_handoff():
    """The module decided a stage was out of scope, then demanded it anyway.

    _not_applicable marks stages out of scope only on positive evidence -- an approved brief
    that does not promise candidates -- and records the reason in the researcher's own words.
    gaps_behind_a_handoff filtered on needed_for_handoff but not on applicable, so a thread
    that characterised an imported peptide and then agreed to a write-up was told its handoff
    rested on missing Design constraints, Sequences, Shortlist, Use environment and
    Formulation: five stages this same module had already ruled out, each costing the turn a
    clause to re-justify. _reachable had the same gap and would hand such a turn "generation"
    as the next thing to go and do.
    """
    from studio.pipeline import gaps_behind_a_handoff, stage_status

    brief = {"status": "answered", "response": "同意",
             "payload": {"design_brief": {"deliverables": ["illustrated_report"]},
                         "input_id": "design_brief"}}
    snapshot = {"plan": {"objective": "对我手上这条肽做评估并出报告"},
                "research_items": [{"kind": "characterization"}, {"kind": "evaluation"}],
                "artifacts": [{"id": "a1", "kind": "handoff"}], "sources": [{"id": "s1"}],
                "deliveries": [{"artifact_id": "a1"}], "attachments": [], "decisions": [],
                "questions": [brief], "messages": []}

    out_of_scope = [row for row in stage_status(snapshot, [])
                    if not row.get("applicable", True) and row["needed_for_handoff"]]
    assert out_of_scope, "this fixture needs the two flags to diverge to be a test"

    note = gaps_behind_a_handoff(snapshot, []) or ""
    for row in out_of_scope:
        assert row["name_en"] not in note, f"{row['name_en']} was already ruled out"
    # A stage that was never ruled out is still named: the check still has teeth.
    assert "Testing conditions" in note
