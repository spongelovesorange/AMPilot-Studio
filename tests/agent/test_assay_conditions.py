"""Testing an AMP by the routine method gives a wrong number with no sign of it.

Standard susceptibility testing was built for small molecules. Disk diffusion can
mask a cationic peptide's activity completely; Mueller-Hinton broth has produced
MICs 3 to more than 20-fold higher than the same broth after anion exchange; most
of the peptide can end up on the tube wall. A researcher who does not know this
runs the routine method and believes the result.

That makes this different from a missing step. A step left out can be added
later; a number measured the wrong way gets used. So the conditions are generated
with the evaluation and written into the report by the server, rather than
offered as something the model can decide to include -- the same model skipped a
formulation review through the exact turn it was built for.
"""
import pytest

from runtime.studio_store import StudioStore
from amp.bench.assay_conditions import assay_conditions, condition_set
from amp.formulation.matrices import PROFILES
from studio import milestones

CANDIDATES = [{"net_charge": 4.55, "length": 12}, {"net_charge": 2.5, "length": 15}]


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / "assay.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design peptides", "first-request", [])
    store.start(task["id"])
    return store, thread, task["id"]


def by_key(conditions):
    return {condition.key: condition for condition in conditions}


def test_every_row_says_what_it_costs_to_leave_the_routine_method_alone():
    """A recommendation is skipped; a quantified error is not."""
    for condition in assay_conditions(PROFILES["tear_film"], CANDIDATES):
        assert condition.routine_zh and condition.peptide_zh, condition.key
        assert condition.cost_zh and condition.cost_en, condition.key
        assert condition.reference, condition.key
        # The cost states a consequence, not a restatement of the advice.
        assert condition.cost_zh != condition.peptide_zh


def test_the_rows_that_matter_most_are_present_with_their_numbers():
    rows = by_key(assay_conditions(PROFILES["tear_film"], CANDIDATES))
    assert "严重低估" in rows["disk_diffusion"].cost_zh
    assert "17.5 g/L" in rows["medium"].cost_zh and ">20" in rows["medium"].cost_zh
    assert "RPMI-1640" in rows["medium"].peptide_zh
    assert "MIC₅₀" in rows["endpoint"].peptide_zh
    assert "90%" in rows["labware"].cost_zh
    assert "0.01% 乙酸" in rows["labware"].peptide_zh and "0.2%" in rows["labware"].peptide_zh
    assert "25 mM" in rows["bicarbonate"].peptide_zh
    assert "50 mM" in rows["salt"].cost_zh


def test_the_matrix_and_the_batch_shape_the_rows_they_should():
    """Generic advice would be the same everywhere; these two rows are not."""
    tears = by_key(assay_conditions(PROFILES["tear_film"], CANDIDATES))
    serum = by_key(assay_conditions(PROFILES["serum"], CANDIDATES))
    assert "115" in tears["salt"].from_context_zh
    assert "140" in serum["salt"].from_context_zh
    # A chronic wound states its own pH; a matrix without one says nothing extra.
    wound = by_key(assay_conditions(PROFILES["wound_exudate"], CANDIDATES))
    assert "7.5" in wound["ph"].from_context_zh
    assert not tears["ph"].from_context_zh

    # The labware row is weighted by how cationic this batch actually is.
    assert "4.5" in tears["labware"].from_context_zh
    mild = by_key(assay_conditions(PROFILES["tear_film"], [{"net_charge": 1.0}]))
    assert not mild["labware"].from_context_zh


def test_it_works_with_no_matrix_and_no_descriptors():
    """A batch evaluated before any formulation review still gets the method rows."""
    rows = by_key(assay_conditions())
    assert {"disk_diffusion", "medium", "endpoint", "bicarbonate", "labware", "salt", "ph"} <= set(rows)
    assert all(not row.from_context_zh for row in rows.values())


def test_the_card_is_built_from_the_evaluation_not_requested_by_the_model():
    card = milestones.assay_conditions_card(CANDIDATES, PROFILES["preserved_solution"])
    assert card["kind"] == "assay_conditions"
    assert card["matrix_key"] == "preserved_solution"
    assert len(card["conditions"]) == 9
    assert "常规药敏测试" in card["headline_zh"]


def test_the_conditions_reach_the_report_without_the_model_asking(work):
    """A draft cannot leave them out by not thinking of them."""
    from studio.reports import assemble_report
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Candidate evaluation', 'One candidate',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    report = assemble_report(store, thread, task, '固定化短肽设计',
                             [{'heading': '7. 实验方案', 'content': '先做储存稳定性。'}],
                             evaluation_id=item['id'])
    content = store.versions(thread, report['artifact_id'])[0]['content']

    assert '## 测试条件 · 与常规药敏不同的地方' in content
    assert 'RPMI-1640' in content and 'MIC₅₀' in content
    # It sits with the argument, above the generated records, because it changes
    # what someone does at the bench.
    assert content.index('测试条件') < content.index('附录 · 已保存记录')
    # And it is labelled as literature rather than as a result of this research.
    assert '不是本研究的实验结果' in content


def test_the_report_table_is_well_formed(work):
    from studio.reports import assemble_report
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Candidate evaluation', 'One candidate',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    report = assemble_report(store, thread, task, '设计', [{'heading': '7. 实验方案', 'content': '方案。'}],
                             evaluation_id=item['id'])
    content = store.versions(thread, report['artifact_id'])[0]['content']
    table = content[content.index('| 项目 |'):]
    table = table[:table.index('\n\n')]
    lines = [line for line in table.splitlines() if line.startswith('|')]
    # Header, separator and one row per condition, every row five columns.
    assert len(lines) == 2 + 9
    for line in lines:
        assert line.count('|') == 6, line


def cards(store, thread):
    return [e["data"] for e in store.events(thread)
            if e["kind"] == "research.milestone" and e["data"].get("kind") == "assay_conditions"]


def test_the_card_waits_until_this_research_is_heading_for_a_bench(work):
    """The pipeline calls testing conditions the tenth stage of twelve; this fired at the fifth.

    A first-time user asked for sequences to look at and choose from and got eight rows on how
    to run a susceptibility test, and said it made them doubt the order the agent works in.
    The research's own declared order disagreed with its behaviour by five steps.

    Then it was moved to the choice of candidates, which is the seventh stage, and a second
    researcher hit the same wall three stages further on: the card arrived before the
    production route had been put to them at all, and they reported 进度条跳着走. A chosen
    candidate says which peptides, not that anyone is about to make them -- so the trigger is
    now what does say that, a settled route or a saved formulation, both of which come after.
    """
    from studio.tools import StudioTools
    store, thread, task = work
    store.save_item(thread, task, "evaluation", "Candidate evaluation", "2 candidates",
                    {"summary": [{"candidate_id": "AMP-06a911-001"}, {"candidate_id": "AMP-06a911-002"}],
                     "candidates": [{"candidate_id": "AMP-06a911-001"}, {"candidate_id": "AMP-06a911-002"}]})
    tools = StudioTools(store, thread, task)

    # Characterised, but nobody has chosen anything and nothing is being made yet.
    tools._emit_assay_conditions_once()
    assert not cards(store, thread)

    # The researcher picks candidates. That is the shortlist, not the bench: which peptides
    # is settled, how they get made is not, and the card still waits.
    store.record_decision(thread, "先做哪几条", "就用 AMP-06a911-001 和 AMP-06a911-002 继续", "choose-two-candidates",
                          store.snapshot(thread)["thread"]["revision"])
    # Recording a decision cancels the turn it interrupts, so anything it releases lands on
    # the next one -- which is what happens in a real thread.
    later, _ = store.submit(thread, "继续", "after-the-choice", [])
    store.start(later["id"])
    tools = StudioTools(store, thread, later["id"])
    tools._emit_assay_conditions_once()
    assert not cards(store, thread)

    # They settle the route in their own words. Still not the moment: a route says how these
    # would be made, not that anyone is making them, and a researcher who opens with
    # 希望走大肠杆菌重组表达 would otherwise get this card the instant the batch existed.
    routed, _ = store.submit(thread, "这批就走化学合成", "the-route", [])
    store.start(routed["id"])
    tools = StudioTools(store, thread, routed["id"])
    tools._emit_assay_conditions_once()
    assert not cards(store, thread)

    # The artifact that route commits to is what says it. Here, a saved formulation.
    store.save_item(thread, routed["id"], "formulation", "Formulation review", "saline",
                    {"matrices": [{"key": "saline"}]})
    tools = StudioTools(store, thread, routed["id"])
    tools._emit_assay_conditions_once()
    assert len(cards(store, thread)) == 1
    assert cards(store, thread)[0]["conditions"]

    # And only once, however many tools run afterwards.
    tools._emit_assay_conditions_once()
    tools._emit_assay_conditions_once()
    assert len(cards(store, thread)) == 1


def test_it_still_does_not_depend_on_one_named_tool_being_called(work):
    """Hooked to evaluate_candidates it never appeared at all.

    prepare_candidates saves the evaluations itself, so a live run went generation ->
    screening -> formulation -> report with evaluate_candidates never called and no testing
    conditions anywhere. Waiting for the bench must not become waiting for a tool name: a
    saved document is enough on its own.
    """
    from studio.tools import StudioTools
    store, thread, task = work
    store.save_item(thread, task, "evaluation", "Candidate evaluation", "1 candidate",
                    {"summary": [{"candidate_id": "AMP-1"}], "candidates": [{"candidate_id": "AMP-1"}]})
    store.save_artifact(thread, task, "首轮下单与初筛", "文档正文")
    StudioTools(store, thread, task)._emit_assay_conditions_once()
    assert len(cards(store, thread)) == 1


def test_nothing_is_emitted_before_there_is_an_evaluation(work):
    from studio.tools import StudioTools
    store, thread, task = work
    StudioTools(store, thread, task)._emit_assay_conditions_once()
    assert not [e for e in store.events(thread)
                if e["kind"] == "research.milestone" and e["data"].get("kind") == "assay_conditions"]


def test_the_section_survives_an_edit_through_the_update_path(work):
    """A live report reached version 4 without it.

    The section is generated inside assemble_research_report, so a document saved
    or edited through update_document lost it. Which code path last wrote the file
    should not decide whether the researcher is told not to use Mueller-Hinton.
    """
    from studio.document_updates import save_research_document
    store, thread, task = work
    store.save_item(thread, task, "evaluation", "Candidate evaluation", "1 candidate",
                    {"summary": [{"candidate_id": "AMP-1"}], "candidates": [{"candidate_id": "AMP-1"}]})

    saved = save_research_document(store, thread, "设计稿", "# 设计稿\n\n## 7. 实验方案\n\n先做储存稳定性。",
                                   task_id=task)
    content = store.versions(thread, saved["id"])[0]["content"]
    assert "## 测试条件 · 与常规药敏不同的地方" in content
    assert "RPMI-1640" in content and "MIC₅₀" in content

    # Re-saving does not stack a second copy.
    again = save_research_document(store, thread, "设计稿", content,
                                   artifact_id=saved["id"], version=saved["version"], task_id=task)
    twice = store.versions(thread, again["id"])[0]["content"]
    assert twice.count("## 测试条件 · 与常规药敏不同的地方") == 1


def test_a_document_in_a_research_with_no_candidates_is_left_alone(work):
    from studio.document_updates import save_research_document
    store, thread, task = work
    saved = save_research_document(store, thread, "Reading notes", "# Reading notes\n\nSome literature.",
                                   task_id=task)
    assert "Testing conditions" not in store.versions(thread, saved["id"])[0]["content"]


def test_the_section_sits_above_the_appendix(work):
    from studio.document_updates import save_research_document
    store, thread, task = work
    store.save_item(thread, task, "evaluation", "Candidate evaluation", "1 candidate",
                    {"summary": [{"candidate_id": "AMP-1"}], "candidates": [{"candidate_id": "AMP-1"}]})
    body = "# 稿\n\n## 9. 限制\n\n未验证。\n\n---\n\n## 附录 · 已保存记录\n\n生成内容。"
    saved = save_research_document(store, thread, "稿", body, task_id=task)
    content = store.versions(thread, saved["id"])[0]["content"]
    assert content.index("测试条件") < content.index("附录 · 已保存记录")


def test_each_row_says_which_experiment_it_governs():
    """A plan whose readouts are CFU and HPLC does not measure an MIC.

    A live handoff told exactly such a researcher to use MIC50 as their endpoint,
    beside a plan that never runs a susceptibility test. Naming each row's scope
    lets them skip what is not their experiment, without this guessing what they
    intend to run.
    """
    rows = by_key(assay_conditions(PROFILES["wound_exudate"], CANDIDATES))
    for key in ("disk_diffusion", "medium", "endpoint", "bicarbonate"):
        assert "MIC" in rows[key].scope_zh, key
    # Handling the peptide at all, and measuring activity in matrix conditions,
    # are broader than any one assay.
    assert "接触到肽" in rows["labware"].scope_zh
    for key in ("salt", "ph"):
        assert "基质条件" in rows[key].scope_zh, key


def test_a_matrix_value_written_in_english_does_not_land_in_chinese_prose():
    """A Chinese report read "创面渗出液的 pH 是 7.5–9 in chronic wounds"."""
    rows = by_key(assay_conditions(PROFILES["wound_exudate"], CANDIDATES))
    assert "in chronic wounds" not in rows["ph"].from_context_zh
    assert "7.5–9" in rows["ph"].from_context_zh
    from amp.formulation.matrices import PROFILES as P
    for profile in P.values():
        for condition in profile.conditions:
            assert "\\n" not in condition.shown(True)


def test_the_inoculum_is_a_condition_and_not_a_detail():
    """A plan can say "same inoculum" and still not be reproducible.

    The concentration needed to inhibit growth varied by more than 100-fold with
    initial cell density. This row used to state the threshold as 5 x 10^4 cells/mL
    and add that "the standard 5 x 10^5 inoculum already exceeds" it -- which is
    ten-fold low, and inverts the instruction. Loffredo et al. put the effect ABOVE
    the standard inoculum of 5 x 10^5 and report that below it the active
    concentrations stay essentially constant in the micromolar range. So there is
    nothing to gain by going below standard; what matters is not drifting above it.

    The direction is pinned here as well as the number, because the number alone
    was not what made the old text wrong advice.
    """
    row = by_key(assay_conditions(PROFILES["wound_exudate"], CANDIDATES))["inoculum"]
    assert "100" in row.cost_zh and "5 × 10⁵" in row.cost_zh
    assert "5 × 10⁴" not in row.cost_zh
    # The direction: significant ABOVE standard, flat below it.
    assert "ABOVE" in row.cost_en and "constant" in row.cost_en
    assert "高于" in row.cost_zh and "基本恒定" in row.cost_zh
    # It governs killing assays as well as MICs, because both read live bacteria.
    assert "活菌" in row.scope_zh and "MIC" not in row.scope_zh
    # A citation a methods section can actually use, not a title and a year.
    assert "PNAS" in row.reference and "10.1073/pnas.2014364118" in row.reference


def test_the_review_is_shown_the_conditions_the_document_carries(work):
    """Regression: a live grant draft's experiment plan said to write the MIC up as
    "standard broth microdilution: Mueller-Hinton broth", and four inches below, the
    conditions table the same document carries said MHB precipitates cationic peptides
    and returns MICs 3 to more than 20-fold high -- use RPMI-1640. The review passed
    it, because the conditions were the one part of the document it never saw.
    """
    from studio.claim_review import review_context, REVIEW_RULES
    store, thread, task = work
    store.save_item(thread, task, 'evaluation', 'Candidate evaluation', 'One candidate',
                    {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                  'charge_ph': 7.4, 'status': 'unvalidated'}]})
    context = review_context(store, thread, 'assemble_research_report',
                             {'sections': [{'heading': '7. 实验方案',
                                            'content': '按标准 broth microdilution：Mueller-Hinton broth，37 °C 18–24 h。'}]})
    rows = context['assay_conditions_this_document_carries']
    medium = next(r for r in rows if 'Mueller' in str(r.get('routine')))
    assert 'RPMI-1640' in medium['peptide'] and medium['scope']
    assert 'fold' in medium['cost']
    assert all('topic' in r and 'cost' in r for r in rows)
    assert 'assay_conditions_this_document_carries' in REVIEW_RULES


def test_no_evaluation_means_no_conditions_to_contradict(work):
    from studio.claim_review import review_context
    store, thread, task = work
    context = review_context(store, thread, 'assemble_research_report',
                             {'sections': [{'heading': 'Scope', 'content': 'Nothing saved yet.'}]})
    assert context['assay_conditions_this_document_carries'] == []


def test_a_route_named_in_the_opening_message_does_not_bring_it_forward(work):
    """The regression this rule was rewritten for.

    A researcher opened with 希望走大肠杆菌重组表达而不是化学合成. That settles the route in the
    first sentence, so keying this card on the route made it fire the moment the batch
    existed -- closing 测试条件规范 and 使用环境 while screening, shortlist, formulation and
    production were all still open, and sending the progress bar to 制剂与生产 on one answer.
    A decision is not an artifact, which is this repository's own rule, and the card was
    keyed on a decision.
    """
    from studio.tools import StudioTools
    store, thread, task = work
    said = "设计一批抗多重耐药鲍曼不动杆菌的抗菌肽，40-50 aa，希望走大肠杆菌重组表达而不是化学合成"
    opening, _ = store.submit(thread, said, "opening", [])
    store.start(opening["id"])
    store.save_item(thread, opening["id"], "evaluation", "Candidate evaluation", "2 candidates",
                    {"summary": [{"candidate_id": "AMP-06a911-001"}, {"candidate_id": "AMP-06a911-002"}],
                     "candidates": [{"candidate_id": "AMP-06a911-001"}, {"candidate_id": "AMP-06a911-002"}]})
    tools = StudioTools(store, thread, opening["id"])
    tools._emit_assay_conditions_once()
    assert not cards(store, thread), "the card arrived on the strength of a route they only named"
