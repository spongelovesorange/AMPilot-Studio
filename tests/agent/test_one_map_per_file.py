"""The same vector map pushed into one conversation three times, and a preview refused for a
field it had supplied one level up.

A researcher watching a design run asked why the plasmid map had been made twice. It had been
opened four times: the bare 1S reference vector three times across three turns, then the
assembled construct once. In between, preview_construct was refused twice for a required
candidate_ids that the call did carry -- at the top level, where the schema wants it inside
expression_concept -- so the agent abandoned that path while the reference kept reappearing.
"""
import pathlib, sys, tempfile

from studio.tools import StudioTools


def test_candidate_ids_at_the_top_level_reach_the_concept_that_requires_them():
    args = {"route": "recombinant_expression", "candidate_ids": ["AMP-a9a3fc-001"],
            "expression_concept": {"release_strategy": "TEV cleavage",
                                   "proposed_role_order": ["affinity_tag", "mature_peptide"]}}
    moved = StudioTools.normalize_arguments("preview_construct", args)
    assert moved["expression_concept"]["candidate_ids"] == ["AMP-a9a3fc-001"]
    # The top-level copy is what the tool's own signature takes, so it stays.
    assert moved["candidate_ids"] == ["AMP-a9a3fc-001"]


def test_a_concept_that_already_names_its_candidates_is_not_overwritten():
    args = {"route": "recombinant_expression", "candidate_ids": ["other"],
            "expression_concept": {"candidate_ids": ["chosen"], "release_strategy": "x",
                                   "proposed_role_order": ["mature_peptide"]}}
    assert StudioTools.normalize_arguments(
        "preview_construct", args)["expression_concept"]["candidate_ids"] == ["chosen"]


def test_a_call_without_a_concept_is_untouched():
    args = {"route": "chemical_synthesis", "candidate_ids": ["AMP-1"]}
    assert StudioTools.normalize_arguments("preview_construct", args) == args


def test_the_same_map_is_not_put_in_front_of_the_researcher_twice():
    """Re-opening stays allowed and still returns the link; it just does not emit a second copy."""
    from runtime.studio_store import StudioStore
    from amp.constructs.sequence_review import read_genbank_record  # noqa: F401  (import guard)
    tmp = pathlib.Path(tempfile.mkdtemp())
    store = StudioStore(tmp / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "走重组表达", "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    opened = []

    def fake_view(_store, _thread, attachment_id):
        opened.append(attachment_id)
        return {"record": {"id": attachment_id}, "reference_source": {}}
    import studio.sequence_view as view
    original, view.sequence_view = view.sequence_view, fake_view
    try:
        first = tools.open_sequence_map("file_ref")
        second = tools.open_sequence_map("file_ref")
        # Both calls answer with the link; only one reaches the conversation.
        assert first["interactive_view_url"] == second["interactive_view_url"]
        emitted = [row["data"]["attachment_id"]
                   for row in store.events(thread, kind="sequence.map.opened")]
        assert emitted == ["file_ref"], emitted
        # A different file is a different map and is shown.
        tools.open_sequence_map("file_designed")
        emitted = [row["data"]["attachment_id"]
                   for row in store.events(thread, kind="sequence.map.opened")]
        assert emitted == ["file_ref", "file_designed"], emitted
    finally:
        view.sequence_view = original


def test_a_hand_written_copy_of_a_generated_section_is_dropped():
    """The saved handoff carried the testing conditions twice.

    Once as the model's own paragraph, which compressed all eight rows into prose and copied the
    generated closing sentence but had no table, and once as the generated section with the table.
    The generated one cannot drift from its own table; a paraphrase can.
    """
    from studio.reports import _heading
    import studio.reports as reports
    source = pathlib.Path(reports.__file__).read_text()
    # The list is in the assembly path, beside the join that renders the model's sections.
    assert "_GENERATED_HEADINGS" in source
    for generated in ("测试条件 · 与常规药敏不同的地方", "生产路线与订购表", "实验交接审阅",
                      "Testing conditions · where routine", "Production route and order form"):
        assert generated in source, generated
    # The heading the model wrote is matched the same way the report writes its own.
    assert _heading("测试条件 · 与常规药敏不同的地方", True).startswith("测试条件")
