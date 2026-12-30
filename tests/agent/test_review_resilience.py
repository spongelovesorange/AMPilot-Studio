"""A reviewer that returns no verdict must not destroy a finished turn.

Production review receipts: 58 checks, 28 pass, 24 revise, 6 unavailable. Five of
those six were ReadTimeout at the 300s deadline, returning no content at all -- the
whole window went into hidden reasoning. The same draft that timed out at 300s
passed 171s later on the next attempt, so the latency has a long tail rather than
the draft being too large.

The report path already retried once and called that "not a scientific rejection".
The chat path raised on the first failure, so one slow reviewer call discarded an
otherwise complete answer and the researcher had to press retry to have identical
work redone.
"""
import pytest

from studio import claim_review as review_module
from studio.claim_review import (checked_answer, cheaper_reasoning_effort,
                                          retry_unavailable_review)

CONFIG = {"model": "gpt-5.4-mini", "base_url": "https://provider.invalid/v1",
          "api_key": "fixture", "reasoning_effort": "high"}
TIMED_OUT = {"status": "unavailable", "failure_reason": "transport",
             "failure_kind": "ReadTimeout", "elapsed_seconds": 300.1,
             "findings": ["Automated evidence review could not complete."]}


def record(monkeypatch, results):
    """Replace the reviewer with a scripted sequence, capturing each config."""
    seen = []
    def fake(context, config):
        seen.append({"draft": context.get("draft"), "effort": config.get("reasoning_effort")})
        return results[len(seen) - 1]
    monkeypatch.setattr(review_module, "review_claims", fake)
    return seen


def test_a_timeout_is_re_asked_once_with_less_reasoning():
    assert cheaper_reasoning_effort(CONFIG) == "medium"
    assert cheaper_reasoning_effort({**CONFIG, "reasoning_effort": "xhigh"}) == "medium"
    assert cheaper_reasoning_effort({**CONFIG, "reasoning_effort": "medium"}) == "low"
    # Already minimal: the retry repeats the identical request rather than not happening.
    assert cheaper_reasoning_effort({**CONFIG, "reasoning_effort": "low"}) is None


def test_the_retry_asks_about_the_same_draft(monkeypatch):
    seen = record(monkeypatch, [{"status": "pass", "findings": []}])
    notes = []
    result = retry_unavailable_review(TIMED_OUT, {"draft": "Exploratory only."}, CONFIG,
                                      lambda kind, data: notes.append((kind, data)))
    assert result["status"] == "pass"
    assert seen == [{"draft": "Exploratory only.", "effort": "medium"}]
    assert notes[0][0] == "quality.review_retry"
    assert notes[0][1]["previous_reasoning_effort"] == "high"
    assert notes[0][1]["retry_reasoning_effort"] == "medium"


def test_a_minimal_effort_config_still_gets_its_retry(monkeypatch):
    seen = record(monkeypatch, [{"status": "pass", "findings": []}])
    result = retry_unavailable_review(TIMED_OUT, {"draft": "D"}, {**CONFIG, "reasoning_effort": "low"})
    assert result["status"] == "pass" and seen[0]["effort"] == "low"


@pytest.mark.parametrize("reason", ["transport", "output_limit", "invalid_review_schema",
                                    "invalid_finding_schema", "unsupported_finding", "invalid_response"])
def test_every_missing_verdict_is_retried_not_just_timeouts(monkeypatch, reason):
    """None of these is a scientific rejection; each means no verdict arrived."""
    seen = record(monkeypatch, [{"status": "pass", "findings": []}])
    result = retry_unavailable_review({**TIMED_OUT, "failure_reason": reason}, {"draft": "D"}, CONFIG)
    assert result["status"] == "pass" and len(seen) == 1


def test_a_real_finding_is_never_re_asked(monkeypatch):
    """A reviewer that found something has delivered its verdict; re-rolling it
    until it agrees would defeat the check entirely."""
    seen = record(monkeypatch, [{"status": "pass", "findings": []}])
    revise = {"status": "revise", "findings": [{"kind": "biological_overclaim", "quote": "q",
                                               "correction": "c", "basis": "b"}]}
    assert retry_unavailable_review(revise, {"draft": "D"}, CONFIG) is revise
    assert retry_unavailable_review({"status": "pass", "findings": []}, {"draft": "D"}, CONFIG)["status"] == "pass"
    assert seen == []


def test_a_recovered_review_publishes_the_answer_instead_of_failing_the_turn(monkeypatch):
    """The case that cost a finished 3,900-character answer on the live site."""
    seen = record(monkeypatch, [TIMED_OUT, {"status": "pass", "findings": []}])
    draft = "The batch contains no candidate meeting the stated requirement. " * 10
    notes = []
    assert checked_answer({"draft": draft}, CONFIG, lambda kind, data: notes.append(kind)) == draft
    assert [entry["effort"] for entry in seen] == ["high", "medium"]
    # Both attempts are on the receipt, so a reader can see what actually happened.
    assert notes.count("quality.review") == 2 and notes.count("quality.review_retry") == 1


def test_two_failures_in_a_row_publish_the_answer_saying_the_check_never_ran(monkeypatch):
    """This used to raise, and that is what the production numbers argued against.

    Of thirty-eight failed turns in this deployment, twelve died on the claim reviewer, and
    the traceable ones read `status: unavailable, failure_kind: ReadTimeout, elapsed_seconds:
    300.1` -- the check timed out after the work was finished. One of them had answered which
    of two candidates to synthesise first, and the researcher got a red failure.

    The rule that matters is that nothing is presented as checked, and the banner says the
    opposite of checked. The report path had already made this trade for a draft that could
    not be made to pass; this is the same trade for a check that never ran.
    """
    seen = record(monkeypatch, [TIMED_OUT, TIMED_OUT])
    answer = checked_answer({"draft": "Scientific claim. " * 40}, CONFIG, lambda kind, data: None)
    assert "Scientific claim." in answer
    assert "has not been through the pre-publication evidence check" in answer
    assert "ReadTimeout" in answer and "300" in answer
    assert len(seen) == 2  # Bounded: one re-ask, never a loop.


def test_a_review_whose_answer_was_unusable_still_withholds_the_prose(monkeypatch):
    """Only a check that never answered publishes. A malformed review means the reviewer did
    respond and produced something nobody can read, which says less about the network and
    more about this call -- so that keeps the old path and the turn falls back to a receipt.
    """
    record(monkeypatch, [{"status": "unavailable", "failure_reason": "invalid_review_schema",
                          "failure_kind": "ValueError", "findings": []}] * 2)
    with pytest.raises(RuntimeError, match="could not finish"):
        checked_answer({"draft": "Scientific claim. " * 40}, CONFIG, lambda kind, data: None)


def test_a_bookkeeping_failure_names_what_is_actually_outstanding(tmp_path):
    """The gate itself is right -- an answer claiming completion while work is
    outstanding must not be published -- but it said only "a promised result, plan
    update or user question is still outstanding", which tells the researcher
    nothing about what to fix before retrying.
    """
    from runtime.studio_store import StudioStore
    from studio.agent import StudioRunner

    store = StudioStore(tmp_path / "bookkeeping.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design and report.", "client-bookkeeping", [])

    class Engine:
        def __init__(self):
            self.runs = 0

        def run(self, messages, specs, invoke, answer, progress, active, config):
            self.runs += 1
            if self.runs == 1:
                invoke("update_research_plan", {"objective": "Design",
                                                "work_items": [{"id": "w1", "title": "Save the report",
                                                                "status": "in_progress"}],
                                                "required_outputs": ["illustrated_report"]})
            answer("Everything is finished.", True)

    StudioRunner(store, engine_factory=Engine).run(thread, task["id"])
    snapshot = store.snapshot(thread)
    failure = snapshot["tasks"][-1]
    assert failure["status"] == "failed"
    # The promised output is named, so a retry knows what is missing.
    assert "illustrated_report" in failure["error"]
    assert "Research delivery needs attention" in failure["error"]
    # The overclaiming draft is still withheld: that is what this gate is for.
    assert not any(m["role"] == "assistant" and "Everything is finished." in m["text"]
                   for m in snapshot["messages"])


def test_the_retry_is_charged_to_the_same_per_turn_budget(monkeypatch):
    """review_claims charges the budget by mutating its config; a copied config
    would have let the retry run for free and undercount the turn."""
    charged = []
    def fake(context, config):
        config["model_requests"] = config.get("model_requests", 0) + 1
        charged.append((config["reasoning_effort"], config["model_requests"]))
        return {"status": "pass", "findings": []}
    monkeypatch.setattr(review_module, "review_claims", fake)
    config = {**CONFIG, "limited": True, "model_requests": 4}
    retry_unavailable_review(TIMED_OUT, {"draft": "D"}, config)
    assert charged == [("medium", 5)]
    assert config["model_requests"] == 5
    # The caller's own effort is restored, so later calls are not silently downgraded.
    assert config["reasoning_effort"] == "high"


def test_the_recheck_after_a_correction_gets_the_same_retry(monkeypatch):
    """A live turn recovered its first review on the cheaper retry, produced three
    real findings, applied their corrections -- and was then discarded because the
    confirming recheck alone timed out."""
    findings = [{"kind": "numeric_contradiction", "quote": "IC50/MIC 1.575",
                 "correction": "IC50/MIC 1.419", "basis": "saved evaluation",
                 "replacement": "IC50/MIC 1.419"}]
    seen = record(monkeypatch, [{"status": "revise", "findings": findings, "revised_answer": ""},
                                TIMED_OUT,
                                {"status": "pass", "findings": []}])
    draft = "AMP-018 shows IC50/MIC 1.575 across the saved evaluation. " * 20
    result = checked_answer({"draft": draft, "save_tool": "chat_answer"}, CONFIG, lambda kind, data: None)
    assert "IC50/MIC 1.419" in result and "1.575" not in result
    # first review, recheck, then the recheck's own cheaper re-ask.
    assert [entry["effort"] for entry in seen] == ["high", "high", "medium"]


def test_a_recheck_that_times_out_publishes_the_corrected_draft_as_unchecked(monkeypatch):
    """The correction was applied and then the confirming call never returned. Throwing the
    turn away discards a draft that is strictly better than the one that came in -- and the
    researcher is told which failure happened, which is the part that was worth keeping.
    """
    findings = [{"kind": "numeric_contradiction", "quote": "1.575", "correction": "1.419",
                 "basis": "saved evaluation", "replacement": "1.419"}]
    record(monkeypatch, [{"status": "revise", "findings": findings, "revised_answer": ""},
                         TIMED_OUT, TIMED_OUT])
    answer = checked_answer({"draft": "Value 1.575 here. " * 40, "save_tool": "chat_answer"},
                            CONFIG, lambda k, d: None)
    assert "1.419" in answer, "the correction that was applied is in what gets published"
    assert "the check could not run" in answer or "核查没能跑起来" in answer


def test_a_second_finding_is_corrected_instead_of_discarding_the_turn(monkeypatch):
    """The live failure: the recheck found one more numeric claim and handed over the
    exact replacement, and the whole 4.5-minute turn was thrown away anyway."""
    first = [{"kind": "numeric_contradiction", "quote": "1.575", "correction": "1.419",
              "basis": "saved evaluation", "replacement": "1.419"}]
    second = [{"kind": "numeric_contradiction", "quote": "IC50 is the highest here",
               "correction": "it is third of four", "basis": "saved evaluation",
               "replacement": "IC50 is third of four here"}]
    record(monkeypatch, [{"status": "revise", "findings": first, "revised_answer": ""},
                         {"status": "revise", "findings": second, "revised_answer": ""},
                         {"status": "pass", "findings": []}])
    answer = checked_answer({"draft": "Value 1.575 here. IC50 is the highest here. " * 8,
                             "save_tool": "chat_answer"}, CONFIG, lambda k, d: None)
    assert "1.419" in answer and "1.575" not in answer
    assert "IC50 is third of four here" in answer and "IC50 is the highest here" not in answer


def test_a_disagreeing_reviewer_is_bounded_and_the_answer_goes_out_with_its_objections(monkeypatch):
    """The rounds stay bounded; what changed is what happens at the bound.

    A live turn that had read all sixteen candidates and picked three to synthesise
    first failed outright here, and the researcher who asked which three to buy got
    nothing. A flagged sentence is something they can judge; a failed task is not.
    """
    findings = lambda q, r: [{"kind": "numeric_contradiction", "quote": q, "correction": r,
                              "basis": "saved evaluation", "replacement": r}]
    calls = record(monkeypatch, [{"status": "revise", "findings": findings("1.575", "1.419"), "revised_answer": ""},
                                 {"status": "revise", "findings": findings("1.419", "1.500"), "revised_answer": ""},
                                 {"status": "revise", "findings": findings("1.500", "1.575"), "revised_answer": ""}])
    seen = []
    answer = checked_answer({"draft": "Value 1.575 here. " * 40, "save_tool": "chat_answer"}, CONFIG,
                            lambda kind, data: seen.append(kind))
    assert len(calls) == 3, 'the bound itself must not move'
    assert "Value 1.500 here." in answer, 'the corrections that were applied are kept'
    assert "did not clear the pre-publication evidence check" in answer
    assert '"1.500"' in answer and "saved evaluation" in answer, 'the objection is quoted with its basis'
    assert 'quality.review_unresolved' in seen


def test_an_unapplied_quote_stops_instead_of_rereviewing_identical_text(monkeypatch):
    """A quote that is not in the draft changes nothing, so another round would ask
    the same question about the same bytes. It stops -- carrying the objection."""
    calls = record(monkeypatch, [{"status": "revise", "revised_answer": "",
                                  "findings": [{"kind": "numeric_contradiction", "quote": "absent from the draft",
                                                "correction": "x", "basis": "saved evaluation", "replacement": "y"}]},
                                 {"status": "pass", "findings": []}])
    answer = checked_answer({"draft": "Value 1.575 here. " * 40, "save_tool": "chat_answer"}, CONFIG, lambda k, d: None)
    assert len(calls) == 1
    assert answer.startswith("Value 1.575 here.")
    assert "absent from the draft" in answer and "not in the version above" in answer, \
        'a quote the draft never had is carried as a record, not as a warning about text that is there'
    assert "did not clear" not in answer


def test_an_objection_with_nothing_quotable_still_withholds(monkeypatch):
    """The safety net: with no quoted passage there is nothing for the researcher to
    judge, so there is no honest way to publish it."""
    record(monkeypatch, [{"status": "revise", "revised_answer": "", "findings": [{"kind": "numeric_contradiction"}]}])
    with pytest.raises(RuntimeError, match="grounded correction"):
        checked_answer({"draft": "Value 1.575 here. " * 40, "save_tool": "chat_answer"}, CONFIG, lambda k, d: None)


def test_a_sentence_replacement_for_a_mid_sentence_clause_does_not_break_the_prose():
    """The live answer opened with a full stop butted against a comma, because the
    reviewer answered a noun phrase with a whole sentence and the splice was literal."""
    from studio.claim_review import correct_report_claims
    draft = "它比 003 更合适：018 是这批里唯一过你底线的候选，而且在同一套探索性模型里表现更好。"
    finding = {"quote": "018 是这批里唯一过你底线的候选",
               "replacement": "018 在这两条里相对更优，但仍只是探索性输出，不能据此说它已经过线。",
               "correction": "soften", "basis": "saved evaluation"}
    patched = correct_report_claims({"content": draft}, [finding])["content"]
    assert "。，" not in patched and "。而且" not in patched
    assert "不能据此说它已经过线，而且在同一套探索性模型里" in patched


def test_a_replacement_keeps_the_sentence_end_the_quote_owned():
    from studio.claim_review import correct_report_claims
    draft = "This candidate is the only one that clears the bar. The rest are below it."
    finding = {"quote": "This candidate is the only one that clears the bar.",
               "replacement": "This candidate has the widest margin in the batch",
               "correction": "soften", "basis": "saved evaluation"}
    patched = correct_report_claims({"content": draft}, [finding])["content"]
    assert patched.startswith("This candidate has the widest margin in the batch. The rest")


def test_an_ordinary_replacement_is_untouched():
    from studio.claim_review import correct_report_claims
    draft = "Predicted MIC is 27.83 uM for this candidate."
    finding = {"quote": "27.83", "replacement": "27.8", "correction": "round", "basis": "saved evaluation"}
    assert correct_report_claims({"content": draft}, [finding])["content"] == "Predicted MIC is 27.8 uM for this candidate."


def test_the_last_round_correction_is_applied_when_it_is_new_information(monkeypatch):
    """The live chain: the reviewer's own round-0 replacement came back as round-2's
    finding, and the text it handed over that time was both new and right. Publishing
    the passage the check had just called wrong served nobody; applying the replacement
    already in hand costs no review round.
    """
    record(monkeypatch, [
        {"status": "revise", "revised_answer": "", "findings": [
            {"kind": "provenance_invention", "quote": "no trypsin sites", "correction": "no site information given",
             "basis": "saved evaluation", "replacement": "no site information given"}]},
        {"status": "revise", "revised_answer": "", "findings": [
            {"kind": "applicability_overclaim", "quote": "the safest of the three", "correction": "one of three",
             "basis": "saved evaluation", "replacement": "one contrast of three"}]},
        {"status": "revise", "revised_answer": "", "findings": [
            {"kind": "numeric_contradiction", "quote": "no site information given",
             "correction": "7 rule-based cleavage sites", "basis": "exact_sequence_facts give count 7",
             "replacement": "7 rule-based cleavage sites"}]}])
    answer = checked_answer({"draft": "010 has no trypsin sites and is the safest of the three. " * 6,
                             "save_tool": "chat_answer"}, CONFIG, lambda k, d: None)
    assert "7 rule-based cleavage sites" in answer
    assert "no site information given" not in answer.split("---")[0]
    assert "one contrast of three" in answer, 'the earlier correction is kept'
    assert "not in the version above" in answer, 'the replaced wording is listed as a record of the change'
    assert "did not clear" not in answer, "the applied correction is not published under a do-not-cite warning"


def test_a_correction_keeps_the_space_between_chinese_and_a_latin_word():
    """A corrected report read 建议用broth microdilution: the quote began at 标准 and the
    replacement began at broth, so the splice landed exactly on the space and removed
    it. Chinese prose here puts a space either side of a Latin word."""
    from studio.claim_review import _splice
    assert _splice('建议用标准 broth microdilution（MHB）作为基线。',
                   '标准 broth microdilution（MHB）',
                   'broth microdilution（RPMI-1640）') == '建议用 broth microdilution（RPMI-1640）作为基线。'
    assert _splice('先测 MIC 再看毒性。', 'MIC', '牛奶中的杀菌') == '先测 牛奶中的杀菌 再看毒性。'
    assert _splice('这批用MHB。', 'MHB', 'RPMI-1640') == '这批用 RPMI-1640。'
    # English prose is untouched.
    assert _splice('The route is best for every plastic.', 'best for every plastic',
                   'a proposed comparison') == 'The route is a proposed comparison.'


def test_reading_papers_without_citing_them_is_reviewed(tmp_path):
    """The exemption used to be the absence of a citation.

    A live turn searched, read five sources, and told the researcher "文献里 PL-5 喷雾和
    RP557 的糖足工作都说明这条路值得做" with 28 retrieved sources in hand and not one
    marker. Review was skipped because the text contained no 'source:' and the turn had
    saved no evaluation -- so the one answer a non-specialist could not check went out
    unchecked. Reading the literature is the trigger now.
    """
    from studio.claim_review import answer_needs_claim_review
    claim = '文献里 PL-5 喷雾和 RP557 的糖足工作都说明这条路值得做。' * 20
    read = {'activity': [{'task_id': 't1', 'kind': 'tool.completed', 'data': {'name': 'read_source'}}]}
    assert answer_needs_claim_review(claim, read, 't1')
    assert not answer_needs_claim_review(claim, {'activity': []}, 't1')
    assert not answer_needs_claim_review(claim, read, 'another_task')
    assert not answer_needs_claim_review('已保存。', read, 't1'), 'a short receipt is not reviewed'
