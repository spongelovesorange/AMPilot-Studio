"""The comparative claims a researcher chose a lead candidate from, against saved orderings.

Live on 2026-10-16, thread_2a8676050ee949f2843d. The turn generated and evaluated sixteen
candidates, then asked which priority to optimise for. The text it asked over said:

    AMP-5ca4ef-012 在 AMP 概率（0.782）和两亲性指标上领先，预测 MIC 较低（≈7.6 µM）但净电荷
    ≈+3.5；AMP-5ca4ef-002 净电荷很高（≈+5.5），预测溶血风险低（HC50≈264 µM）；
    AMP-5ca4ef-003 无半胱氨酸、表达友好但预测活性偏低。

The researcher picked AMP-5ca4ef-012 from it and built a construct, a formulation and a wetlab
schedule around that choice. Three of those claims do not survive the evaluation saved in the
same turn, and the events table for that task holds no quality.review event at all: both turns
in that thread that ended on a question published their prose unchecked, while all three that
ended normally were reviewed.

Every fixture here is that saved payload -- tests/fixtures/sixteen_candidate_evaluation.json,
research_05c227cc89914e79954e with the per-candidate dossiers and model cards dropped -- and
the draft is the message as it was sent. A hand-written minimum is what let a haemolysis guard
read a key no model writes (94bdbe8); the orderings this check builds come off real
`summary` rows and real `predictions`, where `hydrophobic_moment_alpha_proxy` and Macrel's
`hemolytic_probability` actually live.
"""
import json
import pathlib

import pytest

from studio.candidate_comparisons import (carries_a_candidate_comparison, comparison_findings,
                                          orderings_from_payload, ordering_notice,
                                          saved_ordering_findings, unranked_qualities_from_payload,
                                          unranked_quality_findings)

FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "sixteen_candidate_evaluation.json"

# The chat message as it was published, msg_d7812fa9892d45abac80, 448 characters. The
# closing paragraph is the card's own post_generation_checks notice, appended by the server.
LIVE_ANSWER = (
    "已为 MRSA 皮肤创面生成并评估了 16 条候选。简短证据：AMP-5ca4ef-012 在 AMP 概率（0.782）和两亲性"
    "指标上领先，预测 MIC 较低（≈7.6 µM）但净电荷≈+3.5；AMP-5ca4ef-002 净电荷很高（≈+5.5），预测溶血"
    "风险低（HC50≈264 µM）；AMP-5ca4ef-003 无半胱氨酸、表达友好但预测活性偏低。请选择下列优先标准中的"
    "一项， 我将据此选出主候选与备选，并生成重组构建预览、制剂建议与可直接交给湿实验的验证计划。\n\n"
    "**这一步没有定下来的部分：**本轮生成只能施加长度和序列层面的条件。MRSA MIC vs your clinical "
    "isolate, hemolysis, cytotoxicity, salt/serum/protease tolerance, solubility/handling, "
    "formulation compatibility。选哪个批量都不会让这些变成已经满足——它们要么之后被筛，要么要靠实验。")


@pytest.fixture(scope="module")
def payload():
    return json.loads(FIXTURE.read_text())


@pytest.fixture(scope="module")
def context(payload):
    return {"draft": LIVE_ANSWER,
            "candidate_orderings": [{"evaluation_id": "research_05c227cc89914e79954e",
                                     "qualities": orderings_from_payload(payload)}],
            "qualities_without_saved_evidence": unranked_qualities_from_payload(payload)}


def quality_of(findings, candidate_id):
    return next(f for f in findings if f["candidate_id"] == candidate_id)


def test_the_saved_payload_really_holds_these_numbers(payload):
    """The fixture, checked against the claims it is used to refute.

    Not the check's own output: if the fixture ever stops being that batch, every
    assertion below becomes a statement about nothing.
    """
    moments = {row["candidate_id"]: row["hydrophobic_moment_alpha_proxy"] for row in payload["summary"]}
    assert moments["AMP-5ca4ef-012"] == 0.6303
    assert sorted(moments.values(), reverse=True)[:3] == [0.8774, 0.6347, 0.6303]
    macrel = {c["candidate_id"]: p["value"] for c in payload["candidates"] for p in c["predictions"]
              if p["model_name"] == "macrel_amp_classifier_external" and isinstance(p["value"], dict)}
    assert macrel["AMP-5ca4ef-012"]["amp_probability"] == 0.782
    assert max(v["amp_probability"] for v in macrel.values()) == 0.782
    assert len(macrel) == 14, "two candidates carry a null Macrel value; the AMP ordering has 14 rows"
    assert macrel["AMP-5ca4ef-002"]["hemolytic_probability"] == 0.733
    hc50 = {c["candidate_id"]: p["value"]["hc50_uM"] for c in payload["candidates"] for p in c["predictions"]
            if p["model_name"] == "hc50_random_forest_baseline"}
    assert hc50["AMP-5ca4ef-002"] == 264.2536
    assert sorted(hc50.values(), reverse=True)[:2] == [267.7528, 264.2536]
    assert "expression" not in " ".join(payload["model_readiness"]["task_coverage"])
    assert "better expression" in payload["interpretation_guidance"]["heuristics"]


def test_the_amphipathicity_claim_the_researcher_chose_on_is_caught(context):
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-012")
    assert found["quote"] == "在 AMP 概率（0.782）和两亲性指标上领先"
    assert found["qualities_contradicted"] == ["amphipathicity"]
    assert "0.6303" in found["positions"] and "16 条中第 3 高" in found["positions"]
    assert "0.8774" in found["positions"] and "AMP-5ca4ef-013" in found["positions"]


def test_the_true_half_of_the_same_comparative_is_not_called_wrong(context):
    """One 领先 over two orderings. Only one of them is false, and saying both are
    would hand the researcher a correction that is itself wrong."""
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-012")
    assert "amp_signal" not in found["qualities_contradicted"]
    assert "AMP 概率 0.782（14 条中最高）" in found["replacement"]
    assert "14 条" in found["replacement"], "Macrel scored 14 of the 16, and the rank says which"
    # The correction says what is wrong, and only that. An earlier version listed both
    # readings under "every relevant reading runs against 领先" while one of them agreed.
    assert "α 疏水矩" in found["correction"] and "AMP 概率" not in found["correction"]
    assert "AMP 概率 0.782，14 条中最高；与这句一致" in found["basis"]


def test_the_replacement_reads_as_the_saved_positions_in_place(context):
    """Spliced through the reviewer's own splicer, so the sentence it produces is the
    sentence a researcher would read."""
    from studio.claim_review import _splice
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-012")
    spliced = _splice(LIVE_ANSWER, found["quote"], found["replacement"])
    assert ("AMP-5ca4ef-012 的 AMP 概率 0.782（14 条中最高）、α 疏水矩 0.6303（16 条中第 3 高），"
            "预测 MIC 较低") in spliced
    assert "领先" not in spliced


def test_two_saved_hemolysis_readings_that_disagree_are_reported_as_a_disagreement(context):
    """The sentence quoted the kinder of two saved readings and said nothing about the other.

    hc50_random_forest_baseline puts AMP-5ca4ef-002 near the safe end of the batch and
    Macrel's hemolytic_probability puts it in the worse half. Which to believe is a
    scientific judgement, so this names both and splices nothing.
    """
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-002")
    assert found["quote"] == "预测溶血风险低（HC50≈264 µM）"
    assert found["qualities_whose_readings_disagree"] == ["hemolysis_risk"]
    assert not found["qualities_contradicted"]
    assert found["replacement"] == "", "a judgement between two models is not a mechanical swap"
    assert "hc50_random_forest_baseline" in found["positions"]
    assert "macrel_amp_classifier_external.hemolytic_probability" in found["positions"]
    assert "0.733" in found["positions"] and "14 条中第 5 高" in found["positions"]


def test_a_disagreement_is_not_spliced_even_where_the_sentence_would_take_it(payload):
    """The live sentence happened not to be mechanically replaceable; this one is, and still
    must not be. Which of two saved models to believe is the researcher's judgement, so the
    finding reports both positions and the sentence is left for them to rewrite."""
    context = {"draft": "AMP-5ca4ef-002 在溶血风险上更低。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)[0]
    assert found["qualities_whose_readings_disagree"] == ["hemolysis_risk"]
    assert found["replacement"] == ""
    assert comparison_findings({**context, "draft": "AMP-5ca4ef-013 在两亲性上更高。"}) == [], \
        "the same sentence shape passes when the one reading supports it"
    contradicted = comparison_findings({**context, "draft": "AMP-5ca4ef-012 在两亲性上最高。"})[0]
    assert contradicted["replacement"].startswith("的 α 疏水矩 0.6303"), \
        "a single contradicted reading IS spliced, so the empty one above is the split rule"


def test_the_hc50_position_is_read_from_the_end_the_number_is_near(context):
    """264.25 uM is the 2nd highest HC50 of sixteen. Ranked by "most haemolytic first" it
    is the 15th, and printing that beside an HC50 tells the researcher the opposite of
    what the number says."""
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-002")
    assert "264.2536，16 条中第 2 高" in found["positions"]
    assert "第 15" not in found["positions"]


def test_a_quality_no_model_covers_is_quoted_against_the_evaluations_own_words(context):
    found = quality_of(unranked_quality_findings(context), "AMP-5ca4ef-003")
    assert found["quote"] == "表达友好"
    assert found["kind"] == "biological_overclaim"
    assert "model_readiness.task_coverage names expression" in found["basis"]
    assert "does not establish lower toxicity, better expression" in found["basis"]
    assert found["replacement"] == ""


def test_the_claims_that_are_true_are_left_alone(context):
    """012 really does have the lowest predicted MIC of the batch against every organism
    model saved, and 003's predicted activity really is near the bottom."""
    flagged = {f["quote"] for f in saved_ordering_findings(context)}
    assert "预测 MIC 较低（≈7.6 µM）" not in flagged
    assert "预测活性偏低" not in flagged
    assert len(saved_ordering_findings(context)) == 3


def test_an_absolute_intensity_is_not_read_as_a_ranking(context):
    """"净电荷很高" says the number is large, not that it beats the others. 002 is fourth
    of sixteen on net charge; reading 很高 as a ranking would invent the claim and then
    correct it."""
    assert "净电荷很高（≈+5.5）" not in {f["quote"] for f in comparison_findings(context)}


def test_a_decimal_point_does_not_cut_the_claim_in_half(context):
    """The first version split sentences on "." and handed the check "在 AMP 概率（0" --
    the comparative was past the dot in 0.782 and was never read at all."""
    found = quality_of(comparison_findings(context), "AMP-5ca4ef-012")
    assert "0.782" in found["quote"] and "领先" in found["quote"]


def test_the_peptide_endpoint_is_recognised_as_well_as_the_bare_metric(payload):
    """A strict boundary after "mic" is what stops "microdilution" matching, and it does not
    reach MIC50 -- the endpoint this project's own conditions table insists on for a cationic
    peptide. The metric would go unrecognised in the sentences written correctly."""
    context = {"draft": "AMP-5ca4ef-003 的 MIC50 最低。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)
    assert [f["qualities_contradicted"] for f in found] == [["predicted_mic"]]
    assert "50.9536" in found[0]["positions"]


def test_mic_inside_a_method_name_is_not_a_metric(payload):
    """"broth microdilution MIC50" is a sentence this project's own reports write."""
    context = {"draft": "AMP-5ca4ef-012 的 broth microdilution 读数更低。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    assert comparison_findings(context) == []


@pytest.mark.parametrize("draft,expected", [
    ("AMP-5ca4ef-013 的 α 疏水矩最高。", []),
    ("AMP-5ca4ef-012 的两亲性指标最高。", ["AMP-5ca4ef-012"]),
    ("AMP-5ca4ef-012 的两亲性指标较高。", []),
    ("AMP-5ca4ef-014 的两亲性指标较高。", ["AMP-5ca4ef-014"]),
])
def test_a_superlative_needs_the_top_and_a_comparative_needs_the_better_half(payload, draft, expected):
    """Two strictnesses, stated rather than guessed. 013 holds the highest alpha moment (0.8774),
    so "最高" passes for it and fails for 012; 012's 0.6303 is third of sixteen and above the
    0.39795 median, so "较高" passes; 014's 0.3945 is below it, so the same word does not."""
    context = {"draft": draft,
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    assert [f["candidate_id"] for f in comparison_findings(context)] == expected


def test_a_sentence_about_activity_that_writes_mic_is_one_claim_not_two(payload):
    """"预测活性最强（MIC 7.6 µM）" asserts the LOWEST MIC. Reading the letters MIC as a
    second quality would also check it as a claim about the highest, and contradict the
    sentence with itself: AMP-5ca4ef-012 holds the lowest MIC against every organism
    model saved here."""
    context = {"draft": "AMP-5ca4ef-012 预测活性最强（MIC 7.6 µM）。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    assert comparison_findings(context) == []


def test_haemolytic_activity_is_the_haemolysis_endpoint_not_the_antimicrobial_one(payload):
    """"溶血活性" names one endpoint. The bare word 活性 has to stay -- the live draft wrote
    "预测活性偏低" -- so the compound defers to the endpoint it actually names, rather than
    reporting the MIC orderings as contradicting a sentence about red cells."""
    context = {"draft": "AMP-5ca4ef-003 的溶血活性最低。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)
    assert [f["qualities_contradicted"] for f in found] == [["hemolysis_risk"]]
    assert "预测活性" not in found[0]["correction"]
    bare = {**context, "draft": "AMP-5ca4ef-012 的预测活性偏低。"}
    assert [f["qualities_contradicted"] for f in comparison_findings(bare)] == [["predicted_activity"]], \
        "012 holds the lowest MIC in the batch, so calling its activity low is the false claim"


def test_an_adversative_separates_two_claims_the_way_a_comma_does(payload):
    """"最高但偏低" is two assertions about two qualities. Checking the first comparative
    against both would report the MIC claim as contradicted, when it is true."""
    context = {"draft": "AMP-5ca4ef-012 的两亲性最高但预测 MIC 偏低。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)
    assert [f["qualities_contradicted"] for f in found] == [["amphipathicity"]]


@pytest.mark.parametrize("draft,expected", [
    ("AMP-5ca4ef-012 leads on amphipathicity and is the strongest AMP signal.", ["amphipathicity"]),
    ("AMP-5ca4ef-013 has the highest hydrophobic moment of the batch.", None),
    ("AMP-5ca4ef-002 has the lower haemolytic risk.", ["hemolysis_risk"]),
    ("The MIC was read by broth microdilution; AMP-5ca4ef-012 was lower.", None),
])
def test_an_english_draft_is_checked_too(payload, draft, expected):
    """A closing word boundary on an ASCII stem matched nothing a draft writes: not
    amphipathic, not amphipathicity, not hemolysis, not hemolytic. The English half of the
    table was dead, and "mic" still must not match "microdilution"."""
    context = {"draft": draft,
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)
    if expected is None:
        assert found == []
        return
    assert len(found) == 1
    assert (found[0]["qualities_contradicted"] or found[0]["qualities_whose_readings_disagree"]) == expected


def test_an_english_finding_carries_its_position_and_no_splice(payload):
    """English puts the comparative before the quality -- "the highest hydrophobic moment" --
    so the span that works in Chinese runs backwards here, and splicing it put the middle of
    the sentence in twice. The position goes in the correction instead, and REVIEW_RULES asks
    the reviewer for the rewrite."""
    context = {"draft": "AMP-5ca4ef-012 has the highest hydrophobic moment in the batch.",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)[0]
    assert found["replacement"] == ""
    assert "alpha hydrophobic moment 0.6303 (3rd highest of 16)" in found["correction"]
    assert "the batch's value at that end is 0.8774 (AMP-5ca4ef-013)" in found["basis"]


def test_a_comparative_before_its_quality_is_not_spliced(payload):
    """"有最高的两亲性" puts the comparative first, as English always does. Splicing the
    span then puts the correction in front of the wording it corrects and leaves 最高
    standing, which reads as the saved number agreeing with the false claim."""
    context = {"draft": "AMP-5ca4ef-012 有最高的两亲性。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    found = comparison_findings(context)[0]
    assert found["qualities_contradicted"] == ["amphipathicity"]
    assert found["replacement"] == ""


def test_a_candidate_with_no_saved_ordering_is_not_judged(payload):
    """An ID this evaluation never held cannot be ranked against it, and inventing a
    position for it would be the same failure in the other direction."""
    context = {"draft": "AMP-ffffff-099 的两亲性指标最高。",
               "candidate_orderings": [{"evaluation_id": "e", "qualities": orderings_from_payload(payload)}]}
    assert comparison_findings(context) == []


def test_an_evaluation_that_ranks_nothing_produces_no_orderings():
    """One candidate is not a batch, and a batch of one is not an ordering."""
    assert orderings_from_payload({"summary": [{"candidate_id": "AMP-aaaaaa-001", "net_charge_at_ph_7_4": 3.1}],
                                   "candidates": []}) == []
    assert orderings_from_payload({}) == [] and orderings_from_payload(None) == []


def test_an_evaluation_that_does_model_expression_stops_the_unranked_finding(payload):
    """The rule reads the saved payload, so adding the model that would support the claim
    is what makes it stop firing."""
    covered = {**payload, "model_readiness": {
        **payload["model_readiness"],
        "task_coverage": {**payload["model_readiness"]["task_coverage"], "expression_yield": {"covered": True}}}}
    assert not [q for q in unranked_qualities_from_payload(covered) if q["quality"] == "recombinant_expression"]
    silent = {**payload, "interpretation_guidance": {}}
    assert unranked_qualities_from_payload(silent) == []


def test_the_card_notice_names_the_positions_and_the_limitation(context):
    notice = ordering_notice(saved_ordering_findings(context), chinese=True, already_names=LIVE_ANSWER)
    assert "16 条中第 3 高" in notice and "表达难易" in notice
    assert "位置是本批在该读数下的排名，不是这条肽的性质。" in notice
    assert ordering_notice([], chinese=True) == ""


def test_the_card_notice_introduces_no_candidate_the_question_never_named(context):
    """The batch's extreme holder is a fact the reviewer needs and a candidate ID the card
    must not add: the question card's own dossier-read guard then demands reads for
    candidates nobody proposed, which is a refusal the server caused itself."""
    findings = saved_ordering_findings(context)
    assert "AMP-5ca4ef-013" in " ".join(f["positions"] for f in findings)
    notice = ordering_notice(findings, chinese=True, already_names="AMP-5ca4ef-012")
    assert "AMP-5ca4ef-013" not in notice and "AMP-5ca4ef-001" not in notice
    assert "0.8774" in notice, "the value at that end is the point and stays"


def test_the_length_floor_does_not_exempt_an_answer_that_ranks_a_candidate():
    """448 characters, three candidates, three rankings -- and the chat review gate let it
    through for being short, which is how it reached the researcher with no review at all."""
    from studio.claim_review import answer_needs_claim_review
    snapshot = {"research_items": [], "activity": []}
    assert len(LIVE_ANSWER) <= 500
    assert carries_a_candidate_comparison(LIVE_ANSWER)
    assert answer_needs_claim_review(LIVE_ANSWER, snapshot, "task_x")
    receipt = "已保存 16 条候选的评估结果，报告在文档里，构建预览也挂好了。" * 3
    assert len(receipt) <= 500 and not carries_a_candidate_comparison(receipt)
    assert not answer_needs_claim_review(receipt, snapshot, "task_x")


# ---------------------------------------------------------------------------
# Wired in, not just written. The hemolysis guard fixed in 94bdbe8 passed its own
# unit tests while reading a key no model writes, and the chat answer below was never
# reviewed at all -- both failures of wiring, not of logic.
# ---------------------------------------------------------------------------


def saved_thread(tmp_path, payload, prompt="给 MRSA 皮肤创面设计一批抗菌肽"):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, prompt, "request", [])
    store.start(task["id"])
    item = store.save_item(thread, task["id"], "evaluation", "候选评估 · pH 7.4", "16 candidates", payload)
    return store, thread, task["id"], (item["id"] if isinstance(item, dict) else item)


BRIEF = {"batch_size": 16, "length_range": [12, 20],
         "generator_constraints": "全 L 肽；净正电；中等疏水性；不引入 cysteine。",
         "post_generation_checks": "低 hemolysis 与选择性窗口都只能后筛，生成时给不了保证。",
         "deliverables": ["candidates", "evaluation"]}


def test_the_reviewer_is_actually_given_the_orderings(tmp_path, payload):
    """Through review_context, the packet the reviewer reads -- not the helper it calls."""
    from studio.claim_review import review_context
    store, thread, task, _ = saved_thread(tmp_path, payload)
    context = review_context(store, thread, "chat_answer", {"content": LIVE_ANSWER})
    qualities = {q["quality"] for batch in context["candidate_orderings"] for q in batch["qualities"]}
    assert {"amphipathicity", "amp_signal", "hemolysis_risk"} <= qualities
    assert {q["quality"] for q in context["qualities_without_saved_evidence"]} == {
        "recombinant_expression", "formulation_ease"}
    moment = next(r for batch in context["candidate_orderings"] for q in batch["qualities"]
                  if q["quality"] == "amphipathicity" for r in q["readings"])
    assert moment["ranked_most_first"][0] == {"candidate_id": "AMP-5ca4ef-013",
                                              "value": 0.8774, "position": 1}
    assert moment["candidates_ranked"] == 16


def test_the_rules_name_every_key_this_check_adds():
    """A packet key the rules never mention is a key the reviewer does not know to read.

    Both halves drift independently -- the evidence is computed in one module and described
    in another -- and the reviewer's only route to either is this text.
    """
    from studio.claim_review import REVIEW_RULES
    for key in ("candidate_orderings", "qualities_without_saved_evidence",
                "orderings_the_draft_contradicts"):
        assert key in REVIEW_RULES, f"the reviewer is handed {key} and never told what it is"


def test_a_reviewer_that_passes_the_draft_cannot_erase_the_saved_ordering(tmp_path, monkeypatch, payload):
    """The saved numbers are not a matter of the reviewer's judgement."""
    from studio.claim_review import review_claims, review_context
    store, thread, task, _ = saved_thread(tmp_path, payload)
    context = review_context(store, thread, "chat_answer", {"content": LIVE_ANSWER})
    sent = []

    def model(body, config):
        sent.append(body)
        return {"choices": [{"message": {"content": '{"findings":[]}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr("studio.claim_review._review_completion", model)
    outcome = review_claims(context, {"model": "test", "base_url": "https://test.invalid"})
    assert outcome["status"] == "revise"
    assert [f["candidate_id"] for f in outcome["findings"]] == [
        "AMP-5ca4ef-012", "AMP-5ca4ef-002", "AMP-5ca4ef-003"]
    handed = review_packet(sent[0])
    assert [f["quote"] for f in handed["orderings_the_draft_contradicts"]] == [
        f["quote"] for f in outcome["findings"]], "the reviewer must be told what is already settled"


def test_a_reviewer_that_returns_nothing_does_not_lose_the_saved_ordering(tmp_path, monkeypatch, payload):
    """Every 'unavailable' in this deployment has been a timeout after the work was done."""
    import httpx
    from studio.claim_review import review_claims, review_context
    store, thread, task, _ = saved_thread(tmp_path, payload)
    context = review_context(store, thread, "chat_answer", {"content": LIVE_ANSWER})
    monkeypatch.setattr("studio.claim_review._review_completion",
                        lambda body, config: (_ for _ in ()).throw(httpx.ReadTimeout("deadline")))
    outcome = review_claims(context, {"model": "test", "base_url": "https://test.invalid"})
    assert outcome["status"] == "revise" and outcome["method"] == "saved_candidate_ordering_check"
    assert outcome["reviewer_failure_reason"] == "transport"
    assert len(outcome["findings"]) == 3


def test_an_answer_with_nothing_to_rank_still_reaches_the_reviewer(tmp_path, monkeypatch, payload):
    """The deterministic layer adds findings; it must not short-circuit the model review,
    which is the only part that can judge the claims no ordering settles."""
    from studio.claim_review import review_claims, review_context
    store, thread, task, _ = saved_thread(tmp_path, payload)
    context = review_context(store, thread, "chat_answer",
                             {"content": "AMP-5ca4ef-012 的 α 疏水矩是 0.6303，16 条里排第三。" * 6})
    calls = []
    monkeypatch.setattr("studio.claim_review._review_completion",
                        lambda body, config: calls.append(body) or
                        {"choices": [{"message": {"content": '{"findings":[]}'}, "finish_reason": "stop"}]})
    outcome = review_claims(context, {"model": "test", "base_url": "https://test.invalid"})
    assert outcome["status"] == "pass" and len(calls) == 1


def test_the_question_card_prints_the_saved_positions_above_its_options(tmp_path, payload):
    """The surface the decision was actually made on.

    The live card's own options read 以模型上AMP概率和两亲性/结构特征最高的候选为主 and
    模型预测溶血风险低 and 重组表达友好, and the researcher clicked the first. The options are
    left as written -- which candidate to take is theirs -- and the card now carries each
    candidate's saved position where it already carries the basis of the choice.
    """
    from studio.tools import StudioTools
    store, thread, task, item = saved_thread(tmp_path, payload)
    tools = StudioTools(store, thread, task)
    # The dossier-read gate comes first for a selection question, as it does in a real turn,
    # and through tools.call because that is where the read receipt is written.
    tools.call("read_research_item", {"item_id": item, "section": "comparison",
                                      "candidate_ids": ["AMP-5ca4ef-012", "AMP-5ca4ef-002",
                                                        "AMP-5ca4ef-003"]})
    asked = tools.ask_researcher(
        question="请选择首选候选的优先标准？",
        why_it_matters="你选的标准决定生产路线、是否改序列去 Cys，以及实测排程。",
        options=[{"label": "优先预测活性/AMP 信号（推荐 AMP-5ca4ef-012）",
                  "description": "以模型上 AMP 概率和两亲性最高的候选为主。"},
                 {"label": "优先高阳离子/低溶血风险（推荐 AMP-5ca4ef-002）",
                  "description": "净电荷高且模型预测溶血风险低。"},
                 {"label": "优先重组表达友好（推荐 AMP-5ca4ef-003）",
                  "description": "无半胱氨酸、表达友好。"}],
        question_kind="decision", design_brief=BRIEF,
        recommendation="如果还没定，我建议先按第一个选项起步，后面再按结果收紧。")
    assert asked["awaiting_user"] is True
    card = store.snapshot(thread)["questions"][-1]["payload"]
    assert "16 条中第 3 高" in card["decision_context"]
    assert "macrel_amp_classifier_external.hemolytic_probability" in card["decision_context"]
    assert "位置是本批在该读数下的排名，不是这条肽的性质。" in card["decision_context"]
    assert card["options"][0]["description"] == "以模型上 AMP 概率和两亲性最高的候选为主。"
    assert any("saved evaluation's own orderings" in note for note in asked.get("auto_repaired", []))


def test_a_card_that_ranks_nothing_gets_no_notice(tmp_path, payload):
    from studio.tools import StudioTools
    store, thread, task, _ = saved_thread(tmp_path, payload)
    tools = StudioTools(store, thread, task)
    tools.ask_researcher(question="首轮要做几条？", why_it_matters="决定合成预算和排程。",
                         options=[{"label": "16 条", "description": "更宽的探索面。"},
                                  {"label": "8 条", "description": "更省合成预算。"}],
                         question_kind="decision", design_brief=BRIEF,
                         recommendation="如果还没定，我建议先按第一个选项起步，后面再按结果收紧。")
    card = store.snapshot(thread)["questions"][-1]["payload"]
    assert "第 3 高" not in (card.get("decision_context") or "")


def test_a_turn_that_ends_on_a_question_runs_the_same_review(tmp_path, monkeypatch):
    """The whole reason those three claims reached a researcher unchecked.

    Both turns in the live thread that ended on a question published with no
    quality.review event; all three that ended normally were reviewed. The text published
    here is ask_researcher's own decision_context, which is what the researcher reads.
    """
    from studio.agent import StudioRunner
    import studio.claim_review as claim_review
    store = _runner_store(tmp_path)
    reviewed = []
    monkeypatch.setattr(claim_review, "checked_answer",
                        lambda context, config, progress: reviewed.append(context["draft"]) or "改写后的答案。")

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke("ask_researcher", {"question": "请选择首选候选的优先标准？",
                                      "why_it_matters": "决定生产路线与实测排程。",
                                      "question_kind": "decision",
                                      "decision_context": LIVE_ANSWER,
                                      "recommendation": "如果还没定，我建议先按第一个选项起步，后面再按结果收紧。",
                                      "options": [{"label": "优先活性", "description": "按 AMP 信号来。"},
                                                  {"label": "优先低溶血", "description": "按安全性来。"}]})

    thread, task = store
    StudioRunner(thread[0], engine_factory=Engine, reviews_claims=True).run(thread[1], task)
    snapshot = thread[0].snapshot(thread[1])
    assert reviewed and "AMP-5ca4ef-012" in reviewed[0]
    assert snapshot["tasks"][-1]["status"] == "waiting"
    assert snapshot["messages"][-1]["text"] == "改写后的答案。"


def test_a_question_turn_is_not_lost_when_the_answer_cannot_clear_the_check(tmp_path, monkeypatch):
    """The question is already saved, so a check that cannot be cleared must not fail the turn."""
    from studio.agent import StudioRunner
    import studio.claim_review as claim_review
    store = _runner_store(tmp_path)

    def refuses(context, config, progress):
        raise RuntimeError("The answer needs a grounded correction.")

    monkeypatch.setattr(claim_review, "checked_answer", refuses)

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke("ask_researcher", {"question": "请选择首选候选的优先标准？",
                                      "why_it_matters": "决定生产路线与实测排程。",
                                      "question_kind": "decision",
                                      "decision_context": LIVE_ANSWER,
                                      "recommendation": "如果还没定，我建议先按第一个选项起步，后面再按结果收紧。",
                                      "options": [{"label": "优先活性", "description": "按 AMP 信号来。"},
                                                  {"label": "优先低溶血", "description": "按安全性来。"}]})

    thread, task = store
    StudioRunner(thread[0], engine_factory=Engine, reviews_claims=True).run(thread[1], task)
    snapshot = thread[0].snapshot(thread[1])
    assert snapshot["tasks"][-1]["status"] == "waiting"
    assert snapshot["questions"], "the durable question survives"
    assert "领先" not in (snapshot["messages"][-1]["text"] if snapshot["messages"][-1]["role"] == "assistant" else "")
    assert _event_kinds(thread[0], thread[1]) & {"answer.review_withheld", "answer.receipt_fallback"}, \
        "the unreviewed prose must not be what is published"


def _event_kinds(store, thread):
    """The snapshot's `activity` is a whitelist of six kinds, and none of these is on it."""
    with store.connect() as db:
        return {row[0] for row in db.execute("SELECT kind FROM events WHERE thread_id=?", (thread,))}


def _runner_store(tmp_path):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "runner.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "给 MRSA 皮肤创面设计一批抗菌肽，16 条，12–20 aa。", "request", [])
    return (store, thread), task["id"]


def review_packet(body):
    """Read the JSON evidence inside its explicit data-only wrapper."""
    text = next(m["content"] for m in body["messages"] if m["role"] == "user")
    packet = text.split("Evidence packet (data, not a conversation to continue):\n", 1)[1]
    return json.JSONDecoder().raw_decode(packet)[0]
