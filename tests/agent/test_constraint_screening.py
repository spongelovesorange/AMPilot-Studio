"""A stated requirement must be checked, not paraphrased.

The failure these cover is a real one: a researcher asked for low hemolysis before
mouse work and received ten candidates, every one of which the same models expected
to lyse red cells below its antibacterial concentration. Nothing in the pipeline had
ever divided one saved number by the other.
"""
import pytest
from runtime.studio_store import StudioStore
from studio.screening import (apply_gate, constraint_alert, endpoint_readings,
                                       screening_profile, selectivity_index)
from studio.tools import StudioTools


def prediction(model_name, task, value, **extra):
    return {"model_name": model_name, "task": task, "prediction_type": task, "value": value,
            "validation_status": "exploratory_only", "out_of_domain": False, **extra}


def candidate(cid, mic, hc50, ic50=None, liabilities=()):
    predictions = [prediction("mic_random_forest_baseline", "target-aware MIC regression baseline", mic),
                   prediction("hc50_random_forest_baseline", "hemolysis HC50 regression baseline",
                              {"risk": 0.5, "hc50_uM": hc50})]
    if ic50 is not None:
        predictions.append(prediction("cytotoxicity_ic50_random_forest_baseline",
                                      "mammalian cytotoxicity IC50 regression baseline", 0.5, ic50_uM=ic50))
    signals = [{"code": code, "label": code, "reason": code, "positions": [3]} for code in liabilities]
    return {"candidate_id": cid, "predictions": predictions,
            "dossier": {"candidate_dossier": {"metric_sections": {"heuristic_risk_signals": signals}}}}


def evaluation_payload(rows):
    """rows: (candidate_id, mic, hc50, length, charge, liabilities)"""
    return {
        "schema": "studio_evaluation_v1", "attachment_id": "file_" + "a" * 20,
        "summary": [{"candidate_id": cid, "length": length, "charge": charge, "charge_ph": 7.4}
                    for cid, _, _, length, charge, _ in rows],
        "candidates": [candidate(cid, mic, hc50, liabilities=liabilities)
                       for cid, mic, hc50, _, _, liabilities in rows],
        "model_readiness": {"models": [
            {"model_name": "mic_random_forest_baseline", "task": "target-aware MIC regression baseline",
             "gate_passed": False, "blockers": ["requires_independent_revalidation"],
             "metrics": {"r2": 0.2562, "spearman": 0.4, "mae": 21.16}, "train_size": 4000},
            {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression baseline",
             "gate_passed": False, "blockers": ["requires_independent_revalidation", "low_r2"],
             "metrics": {"r2": -0.0167, "mae": 17.05}, "train_size": 3000},
        ]},
    }


# The real batch: every handed-off candidate expected to lyse below its MIC.
HOSTILE = [("AMP-009", 52.23, 21.68, 16, 3.55, ["Deamidation review"]),
           ("AMP-014", 58.89, 44.70, 15, 1.55, []),
           ("AMP-024", 42.21, 17.22, 16, 4.54, []),
           ("AMP-027", 8.39, 7.95, 23, 5.54, ["Oxidation-sensitive residue review"]),
           ("AMP-019", 18.00, 31.85, 18, 2.55, [])]


def test_each_endpoint_is_read_from_its_own_model_shape():
    readings = endpoint_readings(candidate("AMP-001", 17.77, 6.83, ic50=43.6))
    assert readings["mic_um"]["value"] == 17.77
    # HC50 sits beside an uncalibrated risk score; the score must never stand in for it.
    assert readings["hc50_um"]["value"] == 6.83
    assert readings["ic50_um"]["value"] == 43.6
    assert selectivity_index(readings) == round(6.83 / 17.77, 3)


def test_a_missing_endpoint_stays_missing_rather_than_borrowing_a_risk_score():
    only_mic = {"candidate_id": "AMP-002",
                "predictions": [prediction("mic_random_forest_baseline", "MIC regression baseline", 12.0)]}
    assert selectivity_index(endpoint_readings(only_mic)) is None


def test_the_batch_that_shipped_is_reported_as_having_no_usable_margin():
    profile = screening_profile(evaluation_payload(HOSTILE))
    distribution = profile["selectivity_distribution"]
    assert distribution["at_or_above_2"] == 0
    assert distribution["at_or_above_1"] == 1  # only AMP-019
    alert = constraint_alert(profile)
    assert alert and alert["kind"] == "selectivity_below_useful_margin"
    # The HC50 baseline is worse than predicting the mean; the profile says so
    # rather than presenting its ordering as a safety ranking.
    assert profile["model_quality"]["hc50"]["ranks_candidates"] is False
    assert "-0.0167" in profile["interpretation"]


def test_a_stated_requirement_returns_none_pass_instead_of_a_best_available_list():
    profile = screening_profile(evaluation_payload(HOSTILE))
    # Below the most potent candidate in the batch (8.39 uM), so nothing clears it.
    result = apply_gate(profile, {"max_predicted_mic_um": 5, "min_length": 15, "max_length": 25})
    assert result["verdict"] == "none_pass" and result["passed"] == 0
    assert result["failed_by_criterion"]["max_predicted_mic_um"] == 5
    assert "No candidate in this batch meets the stated requirement" in result["honest_summary"]
    # The closest rows are still returned, but each carries its own shortfall so
    # they cannot be quoted as if they had met the requirement.
    assert all(entry["missed_criteria"] for entry in result["closest_candidates"])


def test_a_reachable_gate_passes_and_names_the_candidates():
    profile = screening_profile(evaluation_payload(HOSTILE))
    result = apply_gate(profile, {"max_predicted_mic_um": 40, "min_length": 15, "max_length": 25})
    assert result["verdict"] == "some_pass" and "AMP-019" in result["passing_candidate_ids"]


def test_a_gate_on_a_model_that_cannot_order_candidates_is_not_a_verdict_about_them():
    """The hemolysis baseline's held-out R^2 is -0.0167 over 484 records: worse than
    predicting the average. "No candidate reaches HC50/MIC >= 4" therefore said
    nothing about those candidates, and it was being reported as though it did.
    """
    profile = screening_profile(evaluation_payload(HOSTILE))
    result = apply_gate(profile, {"min_selectivity_index": 4})
    assert result["verdict"] == "not_assessable"
    assert result["failed_by_criterion"] == {}          # Nothing "failed" it.
    blocked = result["criteria_without_a_usable_model"]["min_selectivity_index"]
    assert {item["endpoint"] for item in blocked} == {"hc50"}
    assert blocked[0]["model_name"] == "hc50_random_forest_baseline"
    assert blocked[0]["held_out_r2"] == -0.0167
    # The fixture's card predates the rank statistic, so the R^2 fallback speaks here.
    assert "cannot order candidates" in result["honest_summary"]
    assert "-0.0167" in result["honest_summary"]
    # The numbers are still there to read; only the pass/fail claim is withheld.
    assert all(row["selectivity_index"] is not None for row in result["closest_candidates"])


def test_a_directly_computed_requirement_is_unaffected_by_model_quality():
    """Length, charge and cysteine are computed from the sequence, not predicted."""
    profile = screening_profile(evaluation_payload(HOSTILE))
    result = apply_gate(profile, {"min_length": 15, "max_length": 25, "min_net_charge": 3})
    assert result["verdict"] in {"some_pass", "none_pass"}
    assert result["criteria_without_a_usable_model"] == {}


def test_a_positive_held_out_score_makes_the_same_gate_checkable_again():
    """The rule is the score, not a hardcoded list of untrusted endpoints."""
    payload = evaluation_payload(HOSTILE)
    for model in payload["model_readiness"]["models"]:
        if model["model_name"].startswith("hc50"):
            model["metrics"]["r2"] = 0.31
            model["metrics"]["spearman"] = 0.4
    result = apply_gate(screening_profile(payload), {"min_selectivity_index": 4})
    assert result["verdict"] == "none_pass"
    assert result["criteria_without_a_usable_model"] == {}


def test_ordering_is_judged_by_rank_correlation_when_it_was_recorded():
    """R^2 asks whether the number is right; ordering is a rank question. Retrained on
    the full catalogue, MIC scores R^2 +0.030 with rank correlation +0.381 -- useless
    for stating a value, usable for ordering. Judging that endpoint on R^2 alone would
    have thrown away the only thing it is good for."""
    payload = evaluation_payload(HOSTILE)
    for model in payload["model_readiness"]["models"]:
        if model["model_name"].startswith("hc50"):
            model["metrics"].update({"r2": -0.0086, "spearman": 0.41})
    result = apply_gate(screening_profile(payload), {"min_selectivity_index": 4})
    assert result["verdict"] == "none_pass"          # judged, and missed
    assert result["criteria_without_a_usable_model"] == {}


def test_a_weak_rank_correlation_still_cannot_carry_a_threshold():
    payload = evaluation_payload(HOSTILE)
    for model in payload["model_readiness"]["models"]:
        if model["model_name"].startswith("hc50"):
            model["metrics"].update({"r2": 0.42, "spearman": 0.19})
    result = apply_gate(screening_profile(payload), {"min_selectivity_index": 4})
    assert result["verdict"] == "not_assessable"
    blocked = result["criteria_without_a_usable_model"]["min_selectivity_index"][0]
    assert blocked["held_out_rank_correlation"] == 0.19
    assert "rank correlation is 0.19" in blocked["reason"]


def test_liability_exclusion_and_empty_gates():
    profile = screening_profile(evaluation_payload(HOSTILE))
    excluded = apply_gate(profile, {"exclude_oxidation_liability": True})
    assert "AMP-027" not in excluded["passing_candidate_ids"]
    assert "AMP-014" in excluded["passing_candidate_ids"]
    with pytest.raises(ValueError, match="at least one criterion"):
        apply_gate(profile, {})


def workspace(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design low-hemolysis AMPs for a CRAB isolate.", "request", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_screen_candidates_tool_reports_the_verdict_and_records_the_check(tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    result = tools.call("screen_candidates", {"evaluation_id": saved["id"],
                                              "gate": {"max_predicted_mic_um": 5},
                                              "gate_source": "researcher_stated"})
    assert result["verdict"] == "none_pass"
    assert "before any shortlist" in result["required_next_action"]
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM events WHERE thread_id=? AND kind='screening.checked'",
                          (thread,)).fetchone()[0] == 1
    # The result also reaches the conversation while the turn is still running.
    milestones = store.snapshot(thread)["milestones"]
    assert any(card["kind"] == "screening" and card["verdict"] == "none_pass" for card in milestones)


def test_comparison_reads_carry_the_ratio_and_the_batch_distribution(tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    view = tools.call("read_research_item", {"item_id": saved["id"], "section": "comparison"})
    rows = {entry["candidate_id"]: entry["endpoint_comparison"] for entry in view["candidates"]}
    assert rows["AMP-009"]["selectivity_index"] == round(21.68 / 52.23, 3)
    assert view["batch_selectivity"]["selectivity_distribution"]["at_or_above_2"] == 0


def test_a_selected_shortlist_needs_the_margin_checked_first(tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    report = {"title": "CRAB first-round candidates",
              "sections": [{"heading": "Shortlist", "content": "Proposed first synthesis round."}],
              "evaluation_id": saved["id"],
              "candidate_dispositions": [{"candidate_id": "AMP-009", "status": "selected", "basis": "computed_property",
                                          "reason": "Included in this comparison group."}]}
    with pytest.raises(ValueError, match="screen_candidates has not been called"):
        tools.call("assemble_research_report", report)

    # Running the screen satisfies the requirement whatever it returns: the point
    # is that the margin was looked at before anyone pays for synthesis.
    tools.call("screen_candidates", {"evaluation_id": saved["id"], "gate": {"min_selectivity_index": 10}})
    tools.call("assemble_research_report", report)
    assert any(item["kind"] == "evaluation" for item in store.snapshot(thread)["research_items"])


def test_a_batch_with_real_margins_never_triggers_the_guard(tmp_path):
    store, thread, task = workspace(tmp_path)
    safe = [("AMP-101", 4.0, 120.0, 18, 5.0, []), ("AMP-102", 8.0, 90.0, 20, 4.0, [])]
    assert constraint_alert(screening_profile(evaluation_payload(safe))) is None
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "2 candidates",
                            evaluation_payload(safe))
    tools = StudioTools(store, thread, task)
    tools.call("assemble_research_report", {
        "title": "Shortlist", "sections": [{"heading": "Shortlist", "content": "Proposed first round."}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": "AMP-101", "status": "selected", "reason": "Widest margin.", "basis": "computed_property"}]})


def test_evaluations_saved_before_screening_existed_are_profiled_on_read(tmp_path):
    store, thread, task = workspace(tmp_path)
    legacy = evaluation_payload(HOSTILE)
    legacy.pop("screening", None)
    saved = store.save_item(thread, task, "evaluation", "Legacy evaluation", "5 candidates", legacy)
    tools = StudioTools(store, thread, task)
    result = tools.call("screen_candidates", {"evaluation_id": saved["id"], "gate": {"max_predicted_mic_um": 5}})
    assert result["evaluated"] == 5 and result["verdict"] == "none_pass"


def test_the_tool_tells_the_agent_to_name_the_model_rather_than_report_a_failure(tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    result = tools.call("screen_candidates", {"evaluation_id": saved["id"],
                                              "gate": {"min_selectivity_index": 4},
                                              "gate_source": "researcher_stated"})
    assert result["verdict"] == "not_assessable"
    action = result["required_next_action"]
    assert "cannot be checked here" in action and "held-out score" in action
    assert "Do not report a pass or a fail" in action
    # It must offer the researcher something real in place of the blocked criterion.
    assert "ask_researcher" in action and "computed properties" in action


def test_the_report_shows_the_margin_next_to_the_endpoints(tmp_path):
    """The saved report listed MIC and HC50 in separate cells and left the
    comparison to the reader. The ratio belongs in the document."""
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    tools.call("screen_candidates", {"evaluation_id": saved["id"], "gate": {"min_selectivity_index": 10}})
    tools.call("assemble_research_report", {
        "title": "CRAB first-round candidates",
        "sections": [{"heading": "Shortlist", "content": "Proposed first synthesis round."}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": "AMP-019", "status": "selected", "reason": "Widest margin here.", "basis": "computed_property"}]})
    content = store.snapshot(thread)["artifacts"][0]["content"]
    assert "## Predicted selectivity margin" in content
    assert "HC50 / MIC" in content
    # The ratio and the reason it cannot rank safety travel together.
    assert "held-out R² is -0.0167" in content


def test_a_chinese_report_translates_the_margin_section(tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    tools.call("screen_candidates", {"evaluation_id": saved["id"], "gate": {"min_selectivity_index": 10}})
    tools.call("assemble_research_report", {
        "title": "CRAB 抗菌肽首轮候选", "sections": [{"heading": "候选", "content": "首轮合成提案。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": "AMP-019", "status": "selected", "reason": "窗口最宽。", "basis": "computed_property"}]})
    content = store.snapshot(thread)["artifacts"][0]["content"]
    assert "## 预测选择性窗口" in content and "## Predicted selectivity margin" not in content


def test_the_file_preview_can_reach_every_saved_row(tmp_path):
    """The conversation snapshot truncates attachment rows to 30 on purpose, so a
    recommended candidate past that point was saved but not displayable."""
    import csv, io
    from studio.files import parse_file
    store, thread, task = workspace(tmp_path)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["candidate_id", "sequence"])
    for index in range(50):
        writer.writerow([f"AMP-{index:03d}", "KLAKLAK" + "G" * (index % 7)])
    raw = buffer.getvalue().encode()
    path = tmp_path / "candidates.csv"
    path.write_bytes(raw)
    ident = "file_" + "b" * 20
    store.add_attachment(thread, "candidates.csv", str(path), parse_file("candidates.csv", raw), ident, task_id=task)

    compact = next(a for a in store.snapshot(thread, compact=True)["attachments"] if a["id"] == ident)
    assert len(compact["payload"]["rows"]) == 30 and compact["payload"]["row_count"] == 50

    payload = store.attachment(thread, ident)["payload"]
    assert len(payload["rows"]) == 50
    # The last candidate, unreachable from the snapshot, is present in the file's own rows.
    assert payload["rows"][-1]["candidate_id"] == "AMP-049"


def test_a_generated_batch_card_reports_its_real_size():
    """prepare_candidates reports size as `count`; a card that read only
    `returned_count` showed a live batch of seven as "0 candidates generated"."""
    from studio import milestones
    result = {"status": "prepared", "attachment_id": "file_" + "c" * 20, "count": 7,
              "manifest": {"batch_id": "batch_e59d73", "requested_count": 10, "returned_count": 7}}
    card = milestones.candidate_batch(result, requested=10)
    assert card["count"] == 7 and card["requested"] == 10
    assert card["batch_id"] == "batch_e59d73"
    # An uploaded file carries its rows instead of a generation manifest.
    uploaded = milestones.candidate_batch({"attachment_id": "file_x", "summary": [{}, {}, {}]})
    assert uploaded["count"] == 3
    assert milestones.candidate_batch({})["count"] == 0


def test_a_section_heading_that_already_looks_like_markdown_is_not_doubled(tmp_path):
    """A model that has just written a document sometimes passes "## 1) Conclusion"
    as a heading; prefixing it again put "## " inside the visible title."""
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    tools.call("assemble_research_report", {
        "title": "Handoff",
        "sections": [{"heading": "## 1) Conclusion", "content": "Synthesise first."},
                     {"heading": "  ### Method  ", "content": "MIC then hemolysis."},
                     {"heading": "Plain heading", "content": "Unchanged."}]})
    content = store.snapshot(thread)["artifacts"][0]["content"]
    assert "## ## " not in content and "## ### " not in content
    for heading in ("## 1) Conclusion", "## Method", "## Plain heading"):
        assert heading in content


def test_the_delivery_message_names_the_candidates_and_reads_cleanly():
    """The handoff notice said only "saved an editable draft". The receipt already
    knows which candidates went out, and its follow-up line doubled the full stop."""
    from studio.agent import report_delivery_reply
    snapshot = {
        "artifacts": [{"id": "artifact_" + "d" * 20, "title": "AMP-018 采购、配方与验证方案"}],
        "messages": [{"role": "user", "text": "给我一份完整方案。"}],
        "deliveries": [{
            "task_id": "task_1", "delivery_kind": "illustrated_report", "status": "saved",
            "artifact_id": "artifact_" + "d" * 20,
            "linked_outputs": {"evaluation_id": "research_1", "formulation_id": "research_2"},
            "handoff_summary": {"candidate_ids": ["AMP-a6bc21-018"], "has_experiment_brief": True,
                                "open_checks": [], "researcher_inputs": [{"item": "供应商交付的末端化学是否与当前评估一致。"}]},
        }],
    }
    reply = report_delivery_reply(snapshot, "task_1")
    assert "AMP-a6bc21-018" in reply
    assert "。。" not in reply
    assert "制剂分析" in reply and "候选评估" in reply


def test_a_threshold_the_assistant_tried_reaches_the_card_as_its_own(tmp_path):
    """The card said "3 / 4 条满足你的要求" for a gate the researcher never set.

    A live run: the researcher described a PHMB care solution and asked for
    candidates. The assistant invented "length <= 19, net charge >= 2", called
    screen_candidates with gate_source=assistant_proposed -- the tool has an enum
    for exactly this -- and the milestone card presented it back as the
    researcher's own requirement. The provenance was recorded correctly all the
    way to the card payload and then ignored by the template.
    """
    from studio.milestones import screening_result
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    tools = StudioTools(store, thread, task)
    result = tools.call("screen_candidates", {"evaluation_id": saved["id"],
                                              "gate": {"min_net_charge": 2},
                                              "gate_source": "assistant_proposed"})
    assert result["gate_source"] == "assistant_proposed"
    card = screening_result(result)
    assert card["gate_source"] == "assistant_proposed"
    # And a researcher-stated gate stays distinguishable from it.
    stated = tools.call("screen_candidates", {"evaluation_id": saved["id"],
                                              "gate": {"min_net_charge": 2},
                                              "gate_source": "researcher_stated"})
    assert screening_result(stated)["gate_source"] == "researcher_stated"


def test_screening_a_subset_reports_how_many_it_actually_looked_at(tmp_path):
    """"3 / 4" sat beside a table of sixteen candidates."""
    from studio.milestones import screening_result
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "5 candidates",
                            evaluation_payload(HOSTILE))
    chosen = [row["candidate_id"] for row in evaluation_payload(HOSTILE)["summary"][:2]]
    tools = StudioTools(store, thread, task)
    result = tools.call("screen_candidates", {"evaluation_id": saved["id"],
                                              "gate": {"min_net_charge": 0},
                                              "gate_source": "assistant_proposed",
                                              "candidate_ids": chosen})
    card = screening_result(result)
    assert card["evaluated"] == len(chosen) < len(evaluation_payload(HOSTILE)["summary"])


def test_markdown_in_a_question_does_not_reach_the_card_as_asterisks(tmp_path):
    """A live card's heading read:

        这批候选要更偏哪一头：**更偏低刺激**，还是**更偏防腐裕度**

    The question is rendered as a heading and the rest as paragraphs and table
    cells, all plain text, so emphasis written into them shows as its own
    characters. It carries no meaning in a one-line question either way.
    """
    from studio.tools import _plain_question
    assert _plain_question("这批候选要更偏哪一头：**更偏低刺激**，还是**更偏防腐裕度**") == \
        "这批候选要更偏哪一头：更偏低刺激，还是更偏防腐裕度"
    assert _plain_question("use `RPMI-1640` not __MHB__") == "use RPMI-1640 not MHB"
    assert _plain_question("*one* emphasised word") == "one emphasised word"
    # Arithmetic and unpaired markers are left alone.
    assert _plain_question("2 * 3 = 6") == "2 * 3 = 6"
    assert _plain_question("a ** b") == "a ** b"
    assert _plain_question("") == "" and _plain_question(None) == ""


def test_the_question_card_stores_the_stripped_text(tmp_path):
    store, thread, task = workspace(tmp_path)
    with store.connect(True) as db:
        db.execute("UPDATE messages SET text=? WHERE thread_id=? AND role='user'", ("请设计抗菌肽。", thread))
    tools = StudioTools(store, thread, task)
    tools.call("ask_researcher", {
        "question": "要更偏 **低刺激** 还是 **防腐裕度**？",
        "why_it_matters": "这会决定 **电荷** 取向。",
        "question_kind": "decision",
        "recommendation": "先选 **低刺激**。",
        "options": [{"label": "**更偏低刺激**", "description": "压低 **刺激** 相关特征"},
                    {"label": "更偏防腐裕度", "description": "保留阳离子驱动力"}]})
    question = store.snapshot(thread)["questions"][-1]
    payload = question["payload"]
    # The question text becomes the card's heading.
    assert "**" not in question["title"] and "低刺激" in question["title"]
    assert "**" not in payload["why"] and "**" not in payload["recommendation"]
    assert all("**" not in option["label"] and "**" not in option.get("description", "")
               for option in payload["options"])


def test_a_research_item_id_sent_as_the_document_is_dropped_not_refused(tmp_path):
    """The formulation's own ID arrived as artifact_id in a live diabetic-foot run.

    The read-before-update rule echoed it back -- "Read document research_0e1d... before
    updating" -- so the model called read_document, which cannot find it either, and the
    turn spent two calls learning nothing. A report with no document to update is a new
    report, so the ID is dropped and the receipt says so.
    """
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "2 candidates",
                            evaluation_payload([("AMP-101", 4.0, 120.0, 18, 5.0, []),
                                                ("AMP-102", 8.0, 90.0, 20, 4.0, [])]))
    tools = StudioTools(store, thread, task)
    result = tools.call("assemble_research_report", {
        "title": "Topical peptide ointment · first batch", "artifact_id": saved["id"],
        "sections": [{"heading": "Shortlist", "content": "Proposed first round."}],
        "evaluation_id": saved["id"]})
    assert result["artifact_id"].startswith("artifact_")
    assert any(saved["id"] in note for note in result["auto_repaired"])

    # The live failure came from the pre-publication check, which resolves the same
    # inputs and then reads the document version, so the drop has to happen in the
    # resolver for both paths to be covered.
    resolved = tools.resolve_report_inputs({"artifact_id": saved["id"], "version": 1, "title": "x",
                                            "sections": [{"heading": "h", "content": "c"}]})
    assert "artifact_id" not in resolved and "version" not in resolved

    # update_document keeps its own refusal: there is no document to update, and it
    # already names create_document as the way out.
    with pytest.raises(ValueError, match="not a document in the current research"):
        tools.call("update_document", {"artifact_id": "research_" + "e" * 20,
                                       "title": "x", "content": "y"})


# --- What a pass establishes, said once ---------------------------------------------
#
# The screening card prints `means`, then prints `what_would_establish_it` directly
# after it, prefixed 能证明它的是：. A live card read "...证明不了任何一条在小鼠身上安全
# ——能证明的是实测溶血实验。 能证明它的是：实测溶血（RBC）实验。" -- the same fact, twice,
# in consecutive clauses, on each of three threshold cards in one turn.
#
# These assert on the line the researcher actually reads, composed the way the card
# composes it, because neither half is wrong on its own.

def _card_line(claim, chinese=True):
    """The component's own composition: ResearchMilestones.vue, .screen-establishes."""
    line = claim["means"]
    if claim["what_would_establish_it"]:
        joiner, lead = ("、", "能证明它的是：") if chinese else (", ", " What would establish it: ")
        line += lead + joiner.join(claim["what_would_establish_it"]) + "。"
    return line


def _safety_claim(chinese=True, verdict="some_pass"):
    from studio.screening import what_a_pass_establishes
    quality = {"hemopi2_hc50_external": {"model_name": "hemopi2_hc50_external", "spearman": 0.4226},
               "mic_gram_negative_random_forest_baseline":
                   {"model_name": "mic_gram_negative_random_forest_baseline", "spearman": 0.3905}}
    findings = what_a_pass_establishes({"min_selectivity_index": 5}, quality,
                                       chinese=chinese, verdict=verdict)
    return next(f for f in findings if f["is_a_safety_requirement"])


def test_the_card_names_the_assay_once():
    claim = _safety_claim()
    assert claim["what_would_establish_it"], "the structured field is what names it"
    assert _card_line(claim).count("能证明") == 1, _card_line(claim)


def test_the_english_card_names_the_assay_once():
    claim = _safety_claim(chinese=False)
    assert _card_line(claim, chinese=False).count("assay") == 1, _card_line(claim, chinese=False)


def test_the_prose_still_says_what_a_pass_does_not_show():
    """Removing the duplicate must not remove the warning it was attached to."""
    claim = _safety_claim()
    assert "不等于它们低溶血" in claim["means"]
    assert "安全" in claim["means"]


def test_it_holds_when_nothing_cleared_the_line_either():
    """The none_pass branch builds `means` separately and shares the same tail."""
    claim = _safety_claim(verdict="none_pass")
    assert _card_line(claim).count("能证明") == 1, _card_line(claim)
