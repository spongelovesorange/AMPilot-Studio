"""A published peptide named as a control brings its measured numbers with it.

The diabetic-foot ulcer run named pexiganan acetate as the positive control, cited the
trial it came from, and wrote a 15,000-character report without ever putting its numbers
next to the three candidates it recommended -- while pexiganan sits in this product's own
catalog with twenty MIC records and a measured HC50. The researcher it was written for
does not do biology and could not have known to ask.
"""
import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools


def candidate(cid, length, charge, gravy, mic, hc50, si):
    return {"candidate_id": cid, "length": length, "charge": charge, "charge_ph": 7.4,
            "net_charge_at_ph_7_4": charge, "gravy": gravy, "mass_da": 1959.46,
            "predicted_mic_um": mic, "predicted_hc50_um": hc50, "selectivity_index": si}


# The three candidates the live run recommended, with its own numbers.
BATCH = [candidate("AMP-68b710-005", 16, 6.5865, -0.69, 8.4127, 266.574, 31.687),
         candidate("AMP-68b710-011", 12, 4.5103, -0.18, 16.1153, 218.704, 13.571),
         candidate("AMP-68b710-016", 16, 5.5412, -0.71, 10.7831, 168.419, 15.622)]


def payload():
    return {"schema": "studio_evaluation_v1", "attachment_id": "file_" + "a" * 20,
            "summary": [{k: row[k] for k in ("candidate_id", "length", "charge", "charge_ph",
                                             "net_charge_at_ph_7_4", "gravy", "mass_da")} for row in BATCH],
            "candidates": [{"candidate_id": row["candidate_id"], "sections": {}} for row in BATCH],
            "screening": {"schema": "studio_screening_v1", "model_quality": {},
                          "rows": [{k: row[k] for k in ("candidate_id", "length", "predicted_mic_um",
                                                        "predicted_hc50_um", "selectivity_index")}
                                   | {"net_charge": row["charge"], "charge_ph": 7.4, "liabilities": []}
                                   for row in BATCH]}}


def workspace(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Topical AMP ointment for infected diabetic foot ulcers.", "request", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_a_control_named_in_the_handoff_is_tabulated_with_its_measured_numbers(amp_catalog, tmp_path):
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", payload())
    tools = StudioTools(store, thread, task)
    result = tools.call("assemble_research_report", {
        "title": "糖尿病足溃疡局部抗菌肽药膏：首批候选",
        "sections": [{"heading": "选择与依据", "content": "三条候选作为首轮比较面板。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": row["candidate_id"], "status": "selected",
                                    "reason": "首轮比较臂。", "basis": "computed_property"} for row in BATCH],
        "handoff": {"purpose": "为糖尿病足溃疡建立局部抗菌肽起始方案",
                    "experiments": [{"question": "哪条序列在创面样条件下掉活性最少？",
                                     "comparison": "005 / 011 / 016 在标准与创面样条件下并行",
                                     "controls": ["培养基空白", "vehicle 对照", "pexiganan acetate 作为阳性对照"],
                                     "readout": "S. aureus 与 P. aeruginosa 的 MIC",
                                     "interpretation": "fold-shift 最小者进入配方开发"}]}})

    assert [r["name"] for r in result["reference_peptides"]] == ["MSI-78, Pexiganan"]
    assert result["reference_peptides"][0]["named_as"] == "pexiganan", "the receipt quotes the text in the report, not the index key"
    assert "auto_repaired" not in result, "nothing was wrong with the call; this is not a repair"

    saved_report = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])
    content = saved_report["content"]
    assert "参比肽 · 已发表实测" in content
    assert "GIGKFLKKAKKFGKAFVKILKK" in content, "the reference sequence is named, not just its label"
    # The two gaps the table exists to show: a charge class, and measured against predicted.
    # 8.54 for pexiganan, not the 9 its eight lysines and one arginine count to: the termini
    # are part of a peptide's charge and a 22-mer is short enough for that to show.
    assert "8.54" in content and "4.51–6.59" in content
    assert "18.00" in content and "168.42–266.57" in content
    assert "左侧实测、右侧模型预测，不在同一尺度上" in content
    assert "实测值和预测值不在同一尺度上" in content
    assert "AMPILOT-04197" in content, "the catalog record is the provenance for the measured side"
    # It calibrates the predicted selectivity window, so it sits directly after it
    # rather than somewhere a reader comparing numbers is not looking.
    assert content.index("预测选择性窗口") < content.index("参比肽 · 已发表实测")
    assert "-0.710–" not in content, "a range between two negative numbers needs a readable separator"
    assert "-0.710 到 -0.180" in content


def test_a_generic_control_line_adds_nothing(tmp_path):
    """Only a peptide the catalog actually measures becomes a row.

    The same run's first report said "实验室已验证的阳性对照" -- a control delegated to the
    reader, naming nothing. There is nothing to look up and nothing to tabulate.
    """
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", payload())
    tools = StudioTools(store, thread, task)
    result = tools.call("assemble_research_report", {
        "title": "首批候选", "sections": [{"heading": "选择与依据", "content": "三条候选。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": BATCH[0]["candidate_id"], "status": "selected",
                                    "reason": "首轮。", "basis": "computed_property"}],
        "handoff": {"purpose": "起始方案",
                    "experiments": [{"question": "哪条最稳？", "comparison": "三条并行",
                                     "controls": ["培养基空白", "vehicle 对照", "实验室已验证的阳性对照"],
                                     "readout": "MIC", "interpretation": "最稳者进入主线"}]}})
    assert result["reference_peptides"] == []
    saved_report = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])
    assert "参比肽" not in saved_report["content"]


def test_the_tool_saves_the_reference_and_the_report_uses_it(amp_catalog, tmp_path):
    """A benchmark looked up deliberately reaches the report without being re-derived."""
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", payload())
    tools = StudioTools(store, thread, task)
    looked_up = tools.call("compare_reference_peptide",
                           {"query": "pexiganan", "why": "临床上最接近这个适应症的已发表外用肽"})
    assert looked_up["name"] == "MSI-78, Pexiganan"
    assert looked_up["measured"]["hc50_um"] == 18.0 and looked_up["measured"]["wet_lab_measured"]
    assert looked_up["computed"]["net_charge_ph7_4"] == pytest.approx(8.535, abs=0.01)
    assert looked_up["computed"]["basis"] == "calculated_from_sequence"
    assert looked_up["measured"]["basis"] == "dataset_reported_measurement"

    result = tools.call("assemble_research_report", {
        "title": "首批候选", "sections": [{"heading": "选择与依据", "content": "三条候选。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": BATCH[0]["candidate_id"], "status": "selected",
                                    "reason": "首轮。", "basis": "computed_property"}]})
    # No handoff, no peptide named in the prose: the saved lookup is what carries it.
    assert [r["name"] for r in result["reference_peptides"]] == ["MSI-78, Pexiganan"]
    content = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])["content"]
    assert "参比肽 · 已发表实测" in content and "AMPILOT-04197" in content


def test_an_unknown_name_says_so_instead_of_inventing_a_benchmark(amp_catalog, tmp_path):
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    with pytest.raises(ValueError, match="holds no peptide under that name"):
        tools.call("compare_reference_peptide", {"query": "ampilotin-9"})
    with pytest.raises(ValueError, match="No catalog record has that exact sequence"):
        tools.call("compare_reference_peptide", {"query": "KRIVQRIKDFLRKLWKKLLKWLKK"})


def test_a_cysteine_free_batch_against_a_disulfide_reference_says_they_differ_in_class(amp_catalog, tmp_path):
    """The pig-skin run cited DLP4 and NZX as proof that fermenting this class works,
    then set a cysteine-free brief -- which rules out both peptides it had just cited.
    Each carries six cysteines. The researcher's objection was to the price of
    *synthesising* a disulfide peptide, and secretion in Pichia is the route that folds
    those bonds, so the constraint had travelled to a route where it does not apply.

    Counting cysteines in the two sequences is something a non-specialist can check.
    """
    store, thread, task = workspace(tmp_path)
    data = payload()
    for row, candidate in zip(BATCH, data["candidates"]):
        candidate["local_profiles"] = {"deterministic_profile": {"cys_count": 0}}
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", data)
    tools = StudioTools(store, thread, task)
    tools.call("compare_reference_peptide", {"query": "NZX"})
    result = tools.call("assemble_research_report", {
        "title": "猪渗出性皮炎候选", "sections": [{"heading": "选择与依据", "content": "三条无 Cys 候选。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": BATCH[0]["candidate_id"], "status": "selected",
                                    "reason": "首轮。", "basis": "computed_property"}]})
    content = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])["content"]
    assert "半胱氨酸数" in content
    assert "参比肽靠这些半胱氨酸交联成形（二硫键或硫醚桥），本批全部无 Cys——这不是同一类分子" in content


def test_a_reference_with_no_measured_hc50_is_still_worth_tabulating(amp_catalog, tmp_path):
    """Requiring both endpoints cost the first real case.

    DLP4 has eleven measured MIC records and no HC50 in this catalog, and NZX one MIC and
    no HC50, so the run that cited both as its precedent got no comparison at all. The
    activity scale was the decisive number there: sub-micromolar measured against 10-50 uM
    predicted. A missing HC50 leaves that row unavailable; it does not remove the peptide.
    """
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    for name, cys in (("DLP4", 6), ("NZX", 6)):
        reference = tools.call("compare_reference_peptide", {"query": name})
        assert reference["computed"]["cys_count"] == cys
        assert reference["measured"]["lowest_mic_um"] is not None
        assert reference["measured"]["hc50_um"] is None, 'the case that exposed the over-strict index'
        assert reference["measured"]["per_organism_mic_um"], 'the per-organism values a reader needs'


def test_looking_the_same_reference_up_twice_keeps_one_record(amp_catalog, tmp_path):
    """A live run saved DLP4 and NZX three times each, so provenance listed six entries
    for two peptides. The same benchmark is the same fact."""
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    first = tools.call("compare_reference_peptide", {"query": "NZX"})
    again = tools.call("compare_reference_peptide", {"query": "Plectasin [D9S,M13I,K32R], NZX"})
    items = [i for i in store.snapshot(thread)["research_items"] if i["kind"] == "reference"]
    assert len(items) == 1, 'one peptide, one record'
    assert first["reference_id"] == again["reference_id"]
    assert items[0]["version"] == 2, 'the second lookup is a new version of the same record'


def test_prose_cannot_replace_an_assembled_report(tmp_path):
    """A researcher asked for their measured results to be added to the report.

    The turn called update_document and replaced a 17,000-character assembled report --
    candidate tables, measured-versus-predicted evidence, the reference peptide comparison,
    the plasmid record, what the secretion leader does to the N-terminus -- with a
    4,000-character summary. Everything generated was gone from the version they held.
    """
    store, thread, task = workspace(tmp_path)
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", payload())
    tools = StudioTools(store, thread, task)
    report = tools.call("assemble_research_report", {
        "title": "首批候选与起始开发包",
        "sections": [{"heading": "选择与依据", "content": "三条候选作为首轮比较面板。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": BATCH[0]["candidate_id"], "status": "selected",
                                    "reason": "首轮。", "basis": "computed_property"}]})

    with pytest.raises(ValueError, match="delivered as an illustrated research report"):
        tools.call("update_document", {"artifact_id": report["artifact_id"], "title": "首批候选与起始开发包",
                                       "content": "简短总结：三条候选，实测不理想。", "version": report["version"]})

    # The way through is the report tool itself, and an ordinary note is still allowed.
    again = tools.call("assemble_research_report", {
        "artifact_id": report["artifact_id"],
        "sections": [{"heading": "选择与依据", "content": "按实测更新：两条 >128 µg/mL。"}],
        "evaluation_id": saved["id"]})
    assert again["version"] > report["version"]
    content = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == report["artifact_id"])["content"]
    assert "附录" in content or "Appendix" in content, 'the generated appendix survives the revision'
    tools.call("create_document", {"title": "一页纸小结", "content": "给组会用的短版。"})


def test_a_reference_with_no_measured_hc50_reads_as_unavailable_in_chinese(amp_catalog, tmp_path):
    """The first live table said "Not available" inside a Chinese report, because _number(None)
    returns that string and the localisation was checking for None."""
    store, thread, task = workspace(tmp_path)
    data = payload()
    for candidate in data["candidates"]:
        candidate["local_profiles"] = {"deterministic_profile": {"cys_count": 0}}
    saved = store.save_item(thread, task, "evaluation", "Candidate evaluation · pH 7.4", "3 candidates", data)
    tools = StudioTools(store, thread, task)
    tools.call("compare_reference_peptide", {"query": "NZX"})  # measured MIC, no HC50
    result = tools.call("assemble_research_report", {
        "title": "候选与参比", "sections": [{"heading": "选择与依据", "content": "三条候选。"}],
        "evaluation_id": saved["id"],
        "candidate_dispositions": [{"candidate_id": BATCH[0]["candidate_id"], "status": "selected",
                                    "reason": "首轮。", "basis": "computed_property"}]})
    content = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])["content"]
    assert "| HC50 (µM) | 未提供 |" in content, content[content.find("参比肽"):][:600]
    assert "Not available" not in content, 'no English placeholder anywhere in a Chinese report'
    assert "未提供" in content.split("参比肽")[0], "including the tables that predate this section"
