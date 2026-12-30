"""The difference between the peptide that was designed and the molecule that comes out.

A live run gave a researcher who had said "我不懂分子生物学那块" a Pichia route on
pPICZalphaH6E and never mentioned that the leader it carries leaves Glu-Ala residues on the
secreted product. The catalog's own record for recombinant NZ2114 is 42 residues: the
designed 40-mer with KR still attached. A plasmid map cannot show this.

Sources for the rule, not derived here: the pPICZalpha leader junction is Glu-Lys-Arg /
Glu-Ala-Glu-Ala with the Glu-Ala repeats removed by Ste13; Ste13 processing is often
incomplete, and recombinant beta-lactoglobulin came off as EAEALIVTQ, AEALIVTQ and
EALIVTQ against a native LIVTQ, while an anti-CD33 scFv retained EAEA.
"""
from amp.constructs.sequence_review import secretion_leader_processing

# The real translation of pPICZalphaH6E (GenBank KM035419.1), the vector a live run
# imported. Note SLEKR where the textbook leader reads SLDKR: matching the pro region's
# last residues would have missed this vector.
SHIPPED = ("MRFPSIFTAVLFAASSALAAPVNTTTEDETAQIPAEAVIGYSDLEGDFDVAVLPFSNSTNNGLLFINTTIASIAAKEEGVSLEKR"
           "EAEAELWSPSYYASHHHHHHSSSNNNNNNNNNNLG")


def test_the_shipped_vector_reports_the_spacer_it_will_leave_behind():
    processing = secretion_leader_processing(SHIPPED)
    assert processing["ste13_spacer_present"] == "EAEA"
    assert processing["cloned_flush_with_the_kex2_site"] is False
    assert processing["possible_n_terminal_extensions"] == ["EAEA", "AEA", "EA"]
    assert processing["first_residue_after_kex2"] == "E"
    assert processing["mature_start_if_fully_processed"].startswith("ELWSPSYYAS")
    assert "XhoI" in processing["how_to_get_an_exact_n_terminus"]
    assert processing["basis"] == "derived from this record's own recomputed CDS translation"
    # Two sources disagree on which way P1' pushes, so the tool names the variable.
    assert "does not predict which way" in processing["p1_prime_residue_is_a_variable"]
    assert "cleavage efficiency" in processing["not_established"]


def test_cloning_flush_with_the_kex2_site_is_recognised_as_the_clean_case():
    processing = secretion_leader_processing(SHIPPED.replace("KREAEA", "KR"))
    assert processing["ste13_spacer_present"] is None
    assert processing["cloned_flush_with_the_kex2_site"] is True
    assert processing["possible_n_terminal_extensions"] == []
    assert processing["first_residue_after_kex2"] == "E"


def test_a_cytoplasmic_protein_is_not_given_a_secretion_story():
    assert secretion_leader_processing("MAKLTSAVPVLTARDVAGAVEFWTDRLGFSRDFVEDDFAGVVRDD") is None
    assert secretion_leader_processing("") is None
    assert secretion_leader_processing(None) is None


def test_the_report_tells_the_researcher_what_their_product_will_start_with():
    from studio.reports import _secretion_processing_section
    record = {"features": [{"secretion_leader_processing": secretion_leader_processing(SHIPPED)}]}
    zh = _secretion_processing_section(record, True)
    assert "Kex2 在 Lys-Arg 之后切开" in zh and "`EAEA`" in zh
    assert "EAEALIVTQ" in zh, "the published example is what makes it credible to a non-specialist"
    assert "XhoI" in zh and "2.39" in zh and "4.81" in zh
    assert "Clone flush" not in zh and "cleavage efficiency" not in zh, 'a Chinese document stays in Chinese'
    assert "切割效率" in zh
    en = _secretion_processing_section(record, False)
    assert "Kex2 cleaves after Lys-Arg" in en and "anti-CD33 scFv retained EAEA" in en
    assert _secretion_processing_section({"features": [{"translation_status": "complete_cds_translation_checked"}]}, True) == ""


def test_a_titre_in_the_answer_is_marked_as_an_anchor_not_an_output(tmp_path):
    """The run told a researcher to budget for "几十到一百毫克/5 L".

    It anchored that on HNP-1 at 15.25 mg/L, having itself cited NZX at 965 mg/L from the
    same class of fermentation two turns earlier, and never reconciled the two. The
    construct review it saved in the same turn carries policy.blocked = expression yield
    prediction, so whether the number came out of this system is answerable from state.
    """
    from runtime.studio_store import StudioStore
    from studio.agent import a_yield_figure_needs_its_anchor_named as needs_anchor
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "猪渗出性皮炎的表达路线", "request", [])
    store.start(task["id"])
    review = store.save_item(thread, task["id"], "construct", "Production review · recombinant expression",
                             "pPICZalphaH6E", {"schema": "ampilot_construct_review_v1", "route": "recombinant_expression",
                                               "policy": {"blocked": ["expression yield prediction", "MIC prediction"]}})
    snapshot = store.snapshot(thread)
    budget = "先别按克级承诺，先按几十到一百毫克/5 L 做预算更稳。"
    assert needs_anchor(snapshot, budget, task["id"], store, thread) == review["id"]
    # No titre, nothing to attribute.
    assert needs_anchor(snapshot, "先定载体和菌株，产量以后再说。", task["id"], store, thread) is None
    # A review that does not block yield prediction is not this rule's business. It needs
    # its own thread: a second submit on the same thread does not open a second task.
    elsewhere = store.create_thread()["id"]
    other, _ = store.submit(elsewhere, "另一轮", "request", [])
    store.start(other["id"])
    store.save_item(elsewhere, other["id"], "construct", "Production review", "x",
                    {"policy": {"blocked": ["MIC prediction"]}})
    assert needs_anchor(store.snapshot(elsewhere), budget, other["id"], store, elsewhere) is None


def test_a_saved_construct_review_reaches_the_report_without_being_linked(tmp_path):
    """v3 of a live report named pPICZalphaH6E, KM035419, X-33, the alpha-factor leader and
    Kex2 in prose and linked only the evaluation, so the document the researcher had just
    asked to be able to hand to a student carried none of the checked part: not the
    checksummed DNA record, not the map link, not what that leader does to the N-terminus.

    Requiring the link was tried first and was too narrow -- the next report discussed the
    same construct without naming its accession and escaped. The appendix is what the system
    generates from saved records, and a reviewed DNA record is one, so it is appended and
    labelled as not cited in the text.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "猪渗出性皮炎的表达路线", "request", [])
    store.start(task["id"])
    review = store.save_item(thread, task["id"], "construct", "Production review · recombinant expression",
                             "pPICZalphaH6E", {"schema": "ampilot_construct_review_v1",
                                               "policy": {"blocked": ["expression yield prediction"]},
                                               "sequence_record": {"record_id": "KM035419.1", "length_bp": 3551,
                                                                   "filename": "KM035419.1.reference.gb",
                                                                   "features": [{"secretion_leader_processing":
                                                                                 secretion_leader_processing(SHIPPED)}]}})
    tools = StudioTools(store, thread, task["id"])
    result = tools.call("assemble_research_report", {
        "title": "猪渗出性皮炎表达路线",
        "sections": [{"heading": "生产路线", "content": "毕赤酵母分泌表达，宿主 X-33。"}]})
    content = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == result["artifact_id"])["content"]
    assert "已保存的构建评审 · 本报告正文未引用" in content
    assert "KM035419.1" in content and "3551 bp" in content
    assert f"/#sequence/{thread}/{review['id']}?version=1" in content
    assert "分泌前导对 N 端的影响" in content and "EAEALIVTQ" in content


def test_results_read_but_never_imported_are_flagged_to_the_researcher(tmp_path):
    """A researcher uploaded their own MIC and haemolysis results for three candidates.

    The turn read them, wrote a correct analysis that overturned the predicted selectivity
    window, and left the numbers in the attachment: nothing was imported, so no later
    evaluation or report can carry them as measured. Importing is the researcher's own
    action by design, so the answer has to say so rather than let them assume otherwise.
    """
    from studio.agent import measurements_read_but_not_saved as unsaved
    read = {"activity": [{"task_id": "t1", "kind": "tool.started",
                          "data": {"name": "inspect_measurements", "arguments": {"attachment_id": "file_a"}}}],
            "attachments": [{"id": "file_a", "name": "our-mic-results.csv"}], "measurements": []}
    assert unsaved(read, "t1") == ["our-mic-results.csv"]
    assert unsaved(read, "another") == []
    imported = {**read, "measurements": [{"attachment_id": "file_a", "row_index": 0}]}
    assert unsaved(imported, "t1") == []
    assert unsaved({"activity": [], "attachments": [], "measurements": []}, "t1") == []


def test_measured_haemolysis_below_the_measured_mic_is_never_read_as_a_choice(tmp_path):
    """A researcher imported their own results for two candidates and asked what next.

    001 came back at MIC >256 with HC50 32; 002 at MIC 128 with HC50 96. Both lyse red
    cells below the concentration that kills the bacterium: neither has a window, and no
    formulation change makes one. The turn read this correctly and published "002 比 001
    更好，同时更有活性、也更不伤红细胞" -- a comparison between two dead candidates, written
    as a path forward. translation_risk.lysis_below_the_target already gets this right and
    is reachable only from report assembly, which that turn never ran, so the finding is
    taken from the saved measurements instead of from whichever tool a turn happens to use.
    """
    from runtime.studio_store import StudioStore
    from studio.agent import measured_window_is_inverted as inverted
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "铜绿假单胞菌", "request", [])
    store.start(task["id"])
    store.add_attachment(thread, "measured.csv", "measured.csv", {"bytes": 1}, "file_m1", task["id"])
    store.import_measurements(thread, "file_m1", [
        dict(row, row_index=i) for i, row in enumerate([
        {"candidate_id": "AMP-a9a3fc-001", "endpoint": "MIC", "value": 256.0, "unit": "ug/mL",
         "qualifier": ">", "organism": "Pseudomonas aeruginosa PAO1"},
        {"candidate_id": "AMP-a9a3fc-001", "endpoint": "HC50", "value": 32.0, "unit": "ug/mL",
         "qualifier": "=", "organism": "human erythrocytes"},
        {"candidate_id": "AMP-a9a3fc-002", "endpoint": "MIC", "value": 128.0, "unit": "ug/mL",
         "qualifier": "=", "organism": "Pseudomonas aeruginosa PAO1"},
        {"candidate_id": "AMP-a9a3fc-002", "endpoint": "HC50", "value": 96.0, "unit": "ug/mL",
         "qualifier": "=", "organism": "human erythrocytes"},
    ])])
    snapshot = store.snapshot(thread)
    # The answer the live turn actually published, shortened to the claim it made.
    both = inverted(snapshot, "现在按实测看，002 比 001 更好：002 同时更有活性、也更不伤红细胞。")
    assert [f["candidate_id"] for f in both] == ["AMP-a9a3fc-001", "AMP-a9a3fc-002"]
    # The censored ">256" is a lower bound, which makes 001's inversion stronger, not
    # unreadable -- and it is reported as a bound so the appended line can say so.
    assert both[0]["mic"] == 256.0 and both[0]["mic_is_a_bound"] is True
    assert both[1]["mic_is_a_bound"] is False and both[1]["fold"] == 1.3
    # The bare tail is how both the researcher and the model refer to a candidate in chat.
    assert len(inverted(snapshot, "001 我先按原计划做下去。")) == 1
    # An answer about something else is not interrupted, and one that already made the
    # point is not told twice.
    assert inverted(snapshot, "我把制剂方案记下来了。") == []
    assert inverted(snapshot, "002 的 HC50 低于 MIC，窗口是倒挂的。") == []


def test_an_inverted_window_is_only_claimed_where_the_arithmetic_is_unarguable(tmp_path):
    """A qualifier that leaves the comparison open, and a unit that is not the same scale.

    ">" on HC50 and "<" on MIC both leave the ratio unproven, and µM against µg/mL is not
    a comparison at all without the mass. Each is skipped rather than guessed: a false
    "there is no window" costs the researcher the sequence they actually had.
    """
    from runtime.studio_store import StudioStore
    from studio.agent import measured_window_is_inverted as inverted

    def state(rows):
        store = StudioStore(tmp_path / (str(abs(hash(str(rows)))) + ".sqlite"))
        thread = store.create_thread()["id"]
        task, _ = store.submit(thread, "x", "request", [])
        store.start(task["id"])
        store.add_attachment(thread, "m.csv", "m.csv", {"bytes": 1}, "file_m1", task["id"])
        store.import_measurements(thread, "file_m1", [dict(r, row_index=i) for i, r in enumerate(rows)])
        return store.snapshot(thread)

    said = "001 看起来还行。"
    mic = {"candidate_id": "AMP-1-001", "endpoint": "MIC", "value": 128.0, "unit": "ug/mL", "qualifier": "="}
    # HC50 ">128" could sit above the MIC; nothing is claimed.
    assert inverted(state([mic, dict(mic, endpoint="HC50", value=64.0, qualifier=">")]), said) == []
    # A MIC of "<128" could be below the HC50; likewise.
    assert inverted(state([dict(mic, qualifier="<"), dict(mic, endpoint="HC50", value=64.0)]), said) == []
    # Different scales are not compared.
    assert inverted(state([mic, dict(mic, endpoint="HC50", value=8.0, unit="uM")]), said) == []
    # Same scale under another spelling still compares, and mg/L is µg/mL.
    assert len(inverted(state([dict(mic, unit="mg/L"), dict(mic, endpoint="HC50", value=64.0)]), said)) == 1
    # A window that is the right way round says nothing.
    assert inverted(state([mic, dict(mic, endpoint="HC50", value=512.0)]), said) == []
    # The lowest MIC across strains decides, so a candidate is called inverted only when it
    # is inverted against every strain tested: HC50 64 sits above the 32 MIC on one of them.
    assert inverted(state([mic, dict(mic, value=32.0), dict(mic, endpoint="HC50", value=64.0)]), said) == []
