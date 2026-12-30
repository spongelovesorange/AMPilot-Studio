"""The second design round, checked against the failure it was called to fix.

A researcher measured their first two candidates and both came back with the haemolysis
midpoint below the MIC. The agreed next move was a new batch, which is right: that ratio is
a property of the sequence and no formulation change moves it. The batch that came back had
a median GRAVY of +0.26 against -0.87 for the two that failed -- it had moved toward the
haemolytic profile while being asked to fix haemolysis.

Nothing was wrong with the generator. The conditioning it was handed kept hydrophobicity at
"medium", because nothing connected "these failed on haemolysis" to "condition away from what
tracks haemolysis". The bins are coarse and cannot be steered precisely, so this does not try
to steer them: it checks the batch that came back, which is the same rule the rest of this
codebase follows -- verify the saved artifact, never that the request was honoured.
"""
from amp.design.redesign_against_the_failure import (ANTIMICROBIAL_SET_MEAN_GRAVY,
                                                   HEMOLYTIC_SET_MEAN_GRAVY,
                                                   hydrophobicity_moved,
                                                   redesign_against_the_failure)

# The two that failed, and the replacement batch, from the live run.
FAILED = ["GLSLIKKFIRKL", "KIGKFIKAVGKVAKKAGKY"]
MORE_HYDROPHOBIC = ["FLPIIAKLLGKLF", "ILGKLLSTAWGLLSKL", "VVGAILKVLTTGL"]
LESS_HYDROPHOBIC = ["KRGKQGGKQRSKR", "NLGKRSPKYYKK", "KKHRKHRKHRKK"]


def test_a_replacement_batch_that_moved_the_wrong_way_is_named():
    found = redesign_against_the_failure(FAILED, MORE_HYDROPHOBIC, chinese=True)
    assert found and found["moved_toward_hemolytic_profile"]
    assert found["new_batch_median_gravy"] > found["failed_batch_median_gravy"]
    # It says what it is and what it is not: not a prediction that these will lyse, but that
    # the batch did not move away from what made the last one fail.
    assert "没有朝解决上一批失败原因的方向动" in found["reading"]
    assert "不是说这批一定也会溶血" in found["reading"]
    # And it blocks the wrong lesson. In the study it cites the antimicrobial peptides carried
    # MORE charge than the haemolytic ones, so "lower the charge" is not what this says.
    assert "净电荷不是这里的杠杆" in found["reading"]
    en = redesign_against_the_failure(FAILED, MORE_HYDROPHOBIC)
    assert "did not move away" in en["reading"] and "Net charge is not the lever" in en["reading"]
    assert str(HEMOLYTIC_SET_MEAN_GRAVY) in en["reading"]
    assert str(ANTIMICROBIAL_SET_MEAN_GRAVY) in en["reading"]


def test_a_batch_that_moved_the_right_way_is_not_nagged():
    """It only speaks when saying nothing would let the same failure go out twice."""
    assert redesign_against_the_failure(FAILED, LESS_HYDROPHOBIC) is None
    # And the underlying comparison is still available either way, for the manifest.
    moved = hydrophobicity_moved(FAILED, LESS_HYDROPHOBIC)
    assert moved and moved["moved_toward_hemolytic_profile"] is False


def test_nothing_is_claimed_without_both_sides():
    assert redesign_against_the_failure([], MORE_HYDROPHOBIC) is None
    assert redesign_against_the_failure(FAILED, []) is None
    assert hydrophobicity_moved(None, None) is None
    # Junk in a sequence column does not produce a number.
    assert redesign_against_the_failure(["", None], MORE_HYDROPHOBIC) is None


def test_the_ordinary_chinese_phrase_for_a_prep_hplc_is_recognised():
    """One character made the whole correction silent.

    A researcher wrote 我们实验室没有制备型 HPLC，所以我打算直接订粗品（crude），回来自己跑个柱子
    过一下就行. The pattern required 制备 and HPLC to be adjacent, so 制备型 -- which is the
    ordinary Chinese term, more common than 制备 HPLC -- did not match. They got a careful
    answer about crude peptide that never addressed the reasoning itself: purity is a grade
    the vendor delivers, so having no preparative HPLC is a reason to order it purified, not
    a reason to order crude and try to fix it on a bench that cannot.
    """
    from amp.bench.synthesis_order import no_in_house_purification, purity_is_the_vendors_job
    said = "我们实验室没有制备型 HPLC，所以我打算直接订粗品（crude），回来自己跑个柱子过一下就行。"
    phrase = no_in_house_purification(said)
    assert phrase == "没有制备型 HPLC"
    correction = purity_is_the_vendors_job(phrase, chinese=True)
    assert correction and correction.get("the_consequence_is_not")
    for variant in ("实验室没有制备 HPLC", "没有半制备HPLC", "没有制备级 HPLC",
                    "回来自己跑个柱子", "we have no preparative HPLC", "no semi-prep HPLC",
                    "纯度只能接受粗品"):
        assert no_in_house_purification(variant), variant
    # A lab that has an analytical HPLC for QC has said nothing about purification.
    assert not no_in_house_purification("我们有分析型 HPLC 可以做质控")
    assert not no_in_house_purification("订 95% 纯度，附 HPLC 图谱")


def test_a_synthesis_order_waits_for_the_choice_the_construct_tools_already_wait_for(tmp_path):
    """The chemical route was ordering peptides nobody had picked.

    A live run generated 16 candidates, chose 4 itself, priced the order and wrote the whole
    handoff in one turn without asking. The recombinant run beside it stopped and asked before
    building anything for the same kind of choice -- review_formulation, preview_construct and
    design_expression_insert all wait. Which peptides get synthesised costs the researcher
    money and weeks either way; the route does not change whose decision it is.
    """
    import pytest
    from runtime.studio_store import StudioStore, encode, now, uid
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "order.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "隐形眼镜护理液，找短肽替代防腐剂，直接化学合成", "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    # Before a batch exists there is nothing to choose from, and what a vendor will ask for is
    # a fair question to answer early.
    assert tools.synthesis_order_form(candidate_count=4)["fields"]
    store.save_item(thread, task["id"], "generation", "Candidate generation · dd9dc7", "16 proposals",
                    {"batch_id": "batch_dd9dc7"})
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation · pH 7.4", "16 rows",
                    {"candidates": []})
    with pytest.raises(ValueError, match="waits for the researcher to choose"):
        tools.synthesis_order_form(candidate_count=4)
    # A shortlist the agent wrote into its own report does not open the gate. The live
    # chemical run had exactly this -- 纳入比较（报告提案） and no decision -- and it is the
    # sentence this gate is made of: a disposition you wrote is a proposal, not a choice.
    store.save_artifact(thread, task["id"], "首批候选与下单",
                        "| AMP-dd9dc7-007 | 纳入比较（报告提案） | 理由 |") \
        if hasattr(store, "save_artifact") else None
    with store.connect(True) as db:
        db.execute("INSERT INTO artifacts(id,thread_id,title,kind,content,version,stale,updated) "
                   "VALUES(?,?,?,?,?,1,0,?)",
                   (uid("artifact"), thread, "首批候选与下单", "document",
                    "| AMP-dd9dc7-007 | 纳入比较（报告提案） | 理由 |", now()))
    with pytest.raises(ValueError, match="waits for the researcher to choose"):
        tools.synthesis_order_form(candidate_count=4)
    # Once they have actually picked, it prices what they picked.
    with store.connect(True) as db:
        db.execute("INSERT INTO decisions(id,thread_id,title,payload,created) VALUES(?,?,?,?,?)",
                   (uid("decision"), thread, "先做 AMP-dd9dc7-007 和 AMP-dd9dc7-004",
                    encode({"action": "user_choice", "answer": "AMP-dd9dc7-007 + AMP-dd9dc7-004"}), now()))
    assert tools.synthesis_order_form(candidate_count=2)["fields"]


def test_the_order_form_carries_what_a_vendor_actually_asks(tmp_path):
    """Lead time and difficult-sequence risk, which the first live order never mentioned.

    Routine short-peptide synthesis is quoted at about 2-3 weeks and a difficult sequence or a
    high purity grade at up to about 6. What makes a sequence difficult -- runs of hydrophobic
    residues aggregating on the resin -- is largely what makes an antimicrobial peptide work,
    so the candidates most worth testing are the ones most likely to arrive late or off-grade,
    and a batch that arrives split cannot be compared within itself.
    """
    from amp.bench.synthesis_order import synthesis_order
    form = synthesis_order(candidate_count=4, length=13, cysteines=0).as_dict()
    by_key = {f["key"]: f for f in form["fields"]}
    assert "lead_time" in by_key
    lead = by_key["lead_time"]
    assert "2–3" in lead["why_zh"] or "2-3" in lead["why_zh"]
    assert "6" in lead["why_zh"] and "难合成" in lead["field_zh"]
    assert "两个日期" in lead["cost_zh"]
    # And the two commercial numbers the first version left out.
    assert "10–45%" in by_key["net_peptide_content"]["why_zh"]
    assert "20–30%" in by_key["salt_form"]["cost_zh"]
    # With the vendors' own caveat, so this is not read as a charge to add to every order.
    assert "很少是必要的" in by_key["salt_form"]["cost_zh"]


def test_the_order_table_answers_the_quantity_the_researcher_already_named():
    """The table said 6.7 mg while the prose two sections above said 10 mg was fine.

    Both were right and both were reasoned -- 6.7 mg is the plate arithmetic, 10 mg is what
    they had asked for -- and the table never mentioned they had named a figure. The
    deliverable a researcher forwards to a synthesis company is that table, so it carried a
    quantity quietly disagreeing with their own.
    """
    from amp.bench.synthesis_order import quantity_the_researcher_named, synthesis_order

    def quantity(said):
        form = synthesis_order(candidate_count=4, length=13, cysteines=0, researcher_said=said)
        return {f["key"]: f for f in form.as_dict()["fields"]}["quantity"]

    # More than the plate needs: order theirs, and say what the margin buys.
    more = quantity("先每条做 10 mg 拿回来测")["value_zh"]
    assert "6.7 mg" in more and "你说的每条 10 mg 比这个多" in more and "4 条 40 mg" in more
    # Less than it needs: the consequence, not a silent override.
    less = quantity("每条做 2 mg 就行")["value_zh"]
    assert "**低于**" in less and "补一次重复就要重新下单" in less
    # Nothing said, nothing added.
    assert quantity("先做一批看看")["value_zh"].endswith("26.8 mg")
    assert "你说的" not in quantity("先做一批看看")["value_en"]

    # Only per-candidate phrasings are read. A batch total is a different number, and guessing
    # which one they meant is worse than leaving the field to the arithmetic.
    assert quantity_the_researcher_named("先每条做 10 mg") == 10.0
    assert quantity_the_researcher_named("各订 5mg") == 5.0
    assert quantity_the_researcher_named("10 毫克/条") == 10.0
    assert quantity_the_researcher_named("4 条合计 40 mg") is None
    assert quantity_the_researcher_named("板上最高 128 µg/mL") is None
    assert quantity_the_researcher_named("") is None


def test_a_candidate_the_option_gives_up_is_not_recorded_as_chosen(tmp_path):
    """The researcher picked three peptides and the record said four.

    They answered "B 012 + 001 + 016", whose description read 最省的一组。保留最值得先看的三条，
    但少了 013 这个更平衡的比较点。The description is read at all because a label like
    按推荐的三条 names no IDs and the description does -- but the trade-off it explains is
    routinely what the option gives up, so 013 came back as chosen. That is the one record the
    synthesis-order gate reads, so it would have let 013 through.
    """
    from studio.input_needs import _without_what_it_gives_up, researcher_chose_candidates
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "chose.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "导管涂层，化学合成", "req-aaaaaaa", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "generation", "Candidate generation · d081a6", "16",
                    {"batch_id": "batch_d081a6"})
    # The batch the short forms resolve against comes from the evaluation's summary rows,
    # which is where the store derives candidate_ids from.
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "16",
                    {"summary": [{"candidate_id": "AMP-d081a6-%03d" % n}
                                 for n in (1, 5, 12, 13, 16)]})
    from runtime.studio_store import encode, now, uid
    with store.connect(True) as db:
        db.execute("INSERT INTO questions(id,thread_id,task_id,title,payload,status,response,created,updated) "
                   "VALUES(?,?,?,?,?,?,?,?,?)",
                   (uid("question"), thread, task["id"], "这批里先把哪一组带去下单？",
                    encode({"options": [
                        {"label": "A 012 + 001 + 016 + 013", "description": "信息量更高。"},
                        {"label": "B 012 + 001 + 016",
                         "description": "最省的一组。保留最值得先看的三条，但少了 013 这个更平衡的比较点。"}]}),
                    "answered", "B 012 + 001 + 016", now(), now()))
    chosen = researcher_chose_candidates(store.snapshot(thread))
    assert sorted(chosen) == ["AMP-d081a6-001", "AMP-d081a6-012", "AMP-d081a6-016"]
    assert "AMP-d081a6-013" not in chosen

    # Clause by clause, because one sentence carries both halves.
    assert _without_what_it_gives_up("保留最值得先看的三条，但少了 013 这个比较点。") == "保留最值得先看的三条，"
    # A description that only names what it keeps is untouched -- that is why it is read.
    for kept in ("按推荐的三条：012、001、016", "保留 012、001、016 三条继续"):
        assert _without_what_it_gives_up(kept) == kept
    assert "013" not in _without_what_it_gives_up("Keeps 012 and 001, without 013")
