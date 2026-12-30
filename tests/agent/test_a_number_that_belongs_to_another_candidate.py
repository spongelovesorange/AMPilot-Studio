"""A number in a document about one candidate that is a different candidate's value.

A handoff written for AMP-b2bb57-003 said "the most cationic one here is about +11.3". That is
AMP-b2bb57-001's net charge; 003 is +5.55. The sentence is true of the batch and reads as a
fact about the peptide the document is for, and nothing could tell the difference: the
reviewer was handed every candidate's numbers and was never told which one the document was
about.

Stated as a fact, not a finding. A batch comparison legitimately quotes the others, and a
table that names them -- which is what the later run did for all eight of its candidates -- is
exactly how it should be done. What this stops is the reviewer having no way to notice when it
is not.
"""
from studio.claim_review import _numbers_that_belong_to_another_candidate as cross_check

BATCH = [{"summary": [
    {"candidate_id": "AMP-b2bb57-001", "charge": 11.2889, "gravy": -1.53},
    {"candidate_id": "AMP-b2bb57-003", "charge": 5.5532, "gravy": -0.42},
    {"candidate_id": "AMP-b2bb57-007", "charge": 6.5351},
]}]
SUBJECT = {"AMP-b2bb57-003"}


def test_the_sentence_from_the_live_handoff_is_caught():
    found = cross_check("这批里最阳离子的一条净电荷约 11.3，所以这一行对你们这批的影响更大。",
                        BATCH, SUBJECT)
    assert found
    assert found[0]["belongs_to"] == "AMP-b2bb57-001"
    assert found[0]["metric"] == "charge"
    assert found[0]["subject_of_this_document"] == ["AMP-b2bb57-003"]


def test_the_subject_s_own_numbers_are_not_flagged():
    assert cross_check("AMP-b2bb57-003 的净电荷是 5.55，GRAVY -0.42。", BATCH, SUBJECT) == []


def test_small_whole_numbers_are_not_traceable():
    """Lengths and counts match every candidate, so matching one means nothing. Only a value
    carrying a decimal can be traced back to whose it is."""
    assert cross_check("本轮保留 8 条候选，长度 12 到 18 aa。", BATCH, SUBJECT) == []


def test_a_document_with_no_subject_says_nothing():
    """Before anyone has chosen, every candidate is the subject and the question is moot."""
    assert cross_check("这批里最阳离子的一条净电荷约 11.3。", BATCH, set()) == []


def test_a_comparison_table_naming_everyone_is_still_reported_as_a_fact():
    """It is a fact and not a finding: the reviewer decides whether naming it was right. A
    table that gives each candidate its own row is the good case, and it is reported too."""
    found = cross_check("| 001 | 11.29 | | 003 | 5.55 |", BATCH, SUBJECT)
    assert found and found[0]["belongs_to"] == "AMP-b2bb57-001"


def test_it_does_not_run_away_on_a_large_batch():
    big = [{"summary": [{"candidate_id": f"AMP-x-{i:03d}", "charge": 1.0 + i / 100}
                        for i in range(1, 60)]}]
    draft = " ".join(f"{1.0 + i / 100:.2f}" for i in range(1, 60))
    assert len(cross_check(draft, big, {"AMP-x-001"})) <= 12


def test_the_reviewer_is_actually_given_it(tmp_path):
    """Through review_context, not the helper it calls: a check nothing is wired to is a
    check that does not run. The first mutation run on this file was green for exactly that."""
    from runtime.studio_store import StudioStore
    from studio.claim_review import review_context

    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "2 candidates",
                    {"summary": [{"candidate_id": "AMP-b2bb57-001", "charge": 11.2889},
                                 {"candidate_id": "AMP-b2bb57-003", "charge": 5.5532}],
                     "candidates": [{"candidate_id": "AMP-b2bb57-001"},
                                    {"candidate_id": "AMP-b2bb57-003"}]})
    store.record_decision(thread, "先用哪条", "就用 AMP-b2bb57-003 继续", "chose-003",
                          store.snapshot(thread)["thread"]["revision"])

    context = review_context(store, thread, "assemble_research_report", {
        "sections": [{"heading": "测试条件",
                      "content": "AMP-b2bb57-003 往下走。这批里最阳离子的一条净电荷约 11.3。"}]})
    assert context["this_document_is_about"] == ["AMP-b2bb57-003"]
    flagged = context["numbers_that_belong_to_another_candidate"]
    assert flagged and flagged[0]["belongs_to"] == "AMP-b2bb57-001"
