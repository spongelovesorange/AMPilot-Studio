"""The sentences a Chinese report was still printing in English.

A full Chinese run on 2026-10-16 produced 《MRSA 皮肤创面用抗菌肽设计、配方与湿实验验证报告》:
Chinese title, Chinese headings, Chinese prose from the model, and 40 English fragments
underneath them. They were not decoration. They were the evidence-gap lines, the
residue-review signals, the source footnotes, the researcher-decision preamble and the
display label on every predicted endpoint -- the sentences that say "this is not a
measurement" and "this evidence is missing", which is the part of the document a reader
most needs and the part they could not read.

Each of those strings is written by the server, not by the model, so the language is a
property of the code and belongs in a test. `tools/measure_deliverable_language.py` counts
them on a real saved thread; these pin the individual fixes so that a reworded string
cannot quietly go back to English.
"""
import re

import pytest

from runtime.deliverable_language import (PHRASEBOOK, is_chinese, localise, research_card,
                                          space_cjk_and_latin)
from runtime.studio_store import StudioStore
from studio.reports import _prediction_text, assemble_report


@pytest.fixture
def work(tmp_path):
    store = StudioStore(tmp_path / "studio.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "我要针对 MRSA 设计一批抗菌肽候选，用于皮肤创面外用。", "zh-open", [])
    store.start(task["id"])
    return store, thread, task["id"]


# The exact sentences counted in that report, by the source that writes each one.
@pytest.mark.parametrize("english", [
    "Salt robustness remains an evidence gap.",
    "Measured hemolysis or cytotoxicity evidence is not attached to this candidate.",
    "Salt-condition activity is not validated by this evaluation.",
    "Formulation compatibility remains a context review, not performance evidence.",
    "Oxidation-sensitive residue review",
    "Deamidation review",
    "Cys pairing or oxidation-state review",
    "Only the returned passages were reviewed. Numeric conditions describe the published study, "
    "not a validated recipe for this project. Figures and supplements were not read. Raw sequence "
    "strings stay hidden; molecular identity still requires exact record and chemistry verification.",
    "Researcher records at the time this draft was saved. Explicit choices record design intent, "
    "not experimental validation. Legacy question answers retain their original wording and are "
    "identified separately; they do not by themselves establish adoption. Long answers are "
    "excerpted; the complete originals remain in research history.",
    "predicted percent hemolysis by concentration",
    "Macrel's own hemolysis call, a classification score and not an HC50. It is a second "
    "published opinion beside HemoPI2's concentration; neither converts into the other.",
])
def test_every_counted_sentence_has_a_chinese_rendering(english):
    chinese = localise(english)
    assert chinese != english, f"still English in a Chinese report: {english[:70]}"
    assert is_chinese(chinese)


def test_a_phrase_inside_a_longer_phrase_does_not_half_translate_it():
    """"Review signal" is a label in its own right and the opening of a longer limitation.
    Replacing the short one first leaves the long one in two languages at once."""
    both = ("Review signal only; not measured stability, safety, expression, or formulation behavior. "
            "Review signal")
    out = localise(both)
    assert "Review signal only" not in out
    assert "measured stability" not in out


def test_a_count_inside_a_reason_survives_translation():
    assert localise("Cys pairing or oxidation-state review (positions 10): 1 cysteine residue(s) present.") \
        == "Cys 配对与氧化态审查 (positions 10): 含 1 个 Cys 残基。"


def test_english_is_left_alone():
    """localise() runs only on a Chinese report, but it must be a no-op on anything it does
    not know, or an English phrase that happens to appear in a Chinese thread's quoted
    source would be rewritten underneath the quotation marks."""
    untouched = "A sentence this table has never heard of, about nothing in particular."
    assert localise(untouched) == untouched


def test_no_phrasebook_entry_is_dead():
    """A string reworded in the code leaves its pair here matching nothing, and the next
    report prints the new wording in English. This is the only thing that notices."""
    import pathlib
    root = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").exists())
    source = "\n".join(path.read_text(encoding="utf-8")
                       for path in (root / "backend").rglob("*.py")
                       if "deliverable_language" not in path.name)
    # Written across lines as adjacent string literals, so collapse whitespace and close
    # the gap between a closing and an opening quote before matching.
    flat = " ".join(source.split())
    flat = re.sub(r'(["\'])\s*\1', "", flat)
    dead = [english for english in PHRASEBOOK if " ".join(english.split()) not in flat]
    assert dead == [], f"these pairs match nothing the backend writes any more: {dead}"


def test_a_predicted_endpoint_is_labelled_in_the_readers_language():
    one = [{"prediction_type": "predicted MIC uM", "model_name": "mic_random_forest_baseline",
            "value": 5.586, "validation_status": "exploratory"}]
    assert "预测 MIC (µM)" in _prediction_text(one, True)
    assert "预测 MIC" not in _prediction_text(one, False)
    assert "predicted MIC uM" in _prediction_text(one, False)


def test_a_structured_prediction_is_read_as_fields_not_as_a_python_repr():
    """The Macrel row arrived in the report as "{'amp_probability': 0.475, 'is_amp': False,
    ...}": a dict's repr printed into a document, its field names and its own caveat in
    English under a Chinese heading."""
    macrel = [{"prediction_type": "AMP probability (Macrel)", "model_name": "macrel_amp_classifier_external",
               "value": {"amp_probability": 0.475, "is_amp": False,
                         "hemolysis_note": "Macrel's own hemolysis call, a classification score and not an "
                                           "HC50. It is a second published opinion beside HemoPI2's "
                                           "concentration; neither converts into the other."}}]
    text = _prediction_text(macrel, True)
    assert "{" not in text and "'amp_probability'" not in text
    assert "AMP 概率：0.475" in text and "判为 AMP：否" in text
    assert "分类得分" in text


def test_a_dose_series_names_its_concentrations():
    series = [{"prediction_type": "predicted percent hemolysis by concentration",
               "model_name": "hemolysis_percent_random_forest_baseline",
               "value": {"at_25_uM": 3.1, "at_200_uM": 44.0}}]
    text = _prediction_text(series, True)
    assert "25 µM 时" in text and "200 µM 时" in text


def test_a_chinese_thread_names_its_own_research_cards():
    """The card title and subtitle are written by the server, so an English one in a
    Chinese thread is always a bug. They sit at the top of the workspace, above a Chinese
    report: "Candidate evaluation · pH 7.4", "16 candidates · AMP-Select, chemistry, local
    models, database neighbors"."""
    for kind, values in (("evaluation", {"ph": 7.4, "count": 16}),
                         ("generation", {"batch": "5ca4ef", "count": 16}),
                         ("candidate_figure", {}),
                         ("formulation", {"subject": "创面敷料", "publications": 13,
                                          "records": 30, "reviews": 1})):
        title, summary = research_card(kind, True, **values)
        assert is_chinese(title), f"{kind} card title is English in a Chinese thread: {title}"
        assert is_chinese(summary), f"{kind} card summary is English in a Chinese thread: {summary}"
        # The formulation subject is the search query, passed through in whatever language
        # it was written in, so only the parts the server writes are checked here.
        english = {**values, **({"subject": "wound dressing"} if "subject" in values else {})}
        english_title, english_summary = research_card(kind, False, **english)
        assert not is_chinese(english_title) and not is_chinese(english_summary)


def test_the_card_the_report_saves_is_named_in_the_threads_language(work):
    """The one card assemble_report writes itself, checked through the real call rather
    than through the table it reads."""
    store, thread, task = work
    store.save_item(thread, task, "evaluation", "候选评估 · pH 7.4", "fixture", {
        "schema": "studio_evaluation_v1", "environment_ph": 7.4,
        "summary": [{"candidate_id": "AMP-fixture-001", "length": 13, "charge": 5.0,
                     "charge_ph": 7.4, "mass_da": 1500.0}],
        "candidates": [{"candidate_id": "AMP-fixture-001", "predictions": [], "dossier": {}}]})
    assemble_report(store, thread, task, "中文报告",
                    [{"heading": "目标", "content": "针对 MRSA 的设计。"}],
                    evaluation_id=store.snapshot(thread)["research_items"][0]["id"],
                    candidate_dispositions=[{"candidate_id": "AMP-fixture-001",
                                             "status": "selected", "reason": "作为示例保留。",
                                             "basis": "researcher_choice"}])
    figures = [i for i in store.snapshot(thread)["research_items"] if i["kind"] == "figure"]
    assert figures, "the report saved no figure card"
    assert is_chinese(figures[0]["title"]), figures[0]["title"]


def test_a_chinese_sentence_keeps_a_space_before_a_latin_word():
    """A live card read 主流载体是wound dressing 298 篇. The carrier names are the papers'
    own words and stay in them; the space between the scripts is ours."""
    assert space_cjk_and_latin("主流载体是wound dressing 298 篇") == "主流载体是 wound dressing 298 篇"
    assert space_cjk_and_latin("看 `a_code_span` 原样") == "看 `a_code_span` 原样"


def test_an_english_plan_in_a_chinese_thread_is_corrected_without_a_round_trip(work):
    """The plan objective is the title of the card the researcher reads, and open_questions
    is copied verbatim into the report's 待解决的问题 section -- a live Chinese run put both
    in English and nothing downstream translates them. Rule 9 already said to write in the
    researcher's language, so the tool says it again where the English is actually saved.
    A repair, not a refusal: the plan still saves and the turn does not pay a round-trip.
    """
    from studio.tools import StudioTools
    tools = StudioTools(store := work[0], thread := work[1], work[2])
    saved = tools.update_research_plan(
        objective="Design MRSA-active antimicrobial peptides for topical skin-wound use, then "
                  "evaluate, shortlist and draft a wet-lab report",
        open_questions=["Whether the selected candidate can support a real recombinant "
                        "expression construct."])
    assert saved["id"], "the plan was refused instead of repaired"
    told = " ".join(saved.get("auto_repaired", []))
    assert "objective" in told and "open_questions[0]" in told
    assert store.snapshot(thread)["plan"]["objective"].startswith("Design MRSA-active")


def test_a_chinese_plan_is_not_corrected(work):
    from studio.tools import StudioTools
    saved = StudioTools(*work).update_research_plan(
        objective="针对临床分离 MRSA 设计皮肤创面外用抗菌肽候选，并完成评估与湿实验计划",
        open_questions=["所选候选是否支持真实的重组表达构建？"])
    assert "auto_repaired" not in saved


def test_an_english_plan_in_an_english_thread_is_not_corrected(tmp_path):
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "en.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design MRSA-active peptides for a topical wound formulation.",
                           "en-open", [])
    store.start(task["id"])
    saved = StudioTools(store, thread, task["id"]).update_research_plan(
        objective="Design MRSA-active antimicrobial peptides for topical skin-wound use, then "
                  "evaluate, shortlist and draft a wet-lab report",
        open_questions=["Whether the selected candidate can support a real recombinant construct."])
    assert "auto_repaired" not in saved


def test_the_assembled_report_runs_the_phrasebook_over_itself(work):
    """localise() is correct in isolation and does nothing unless assemble_report calls it.
    This is the leak the 40 came through: every individual string had a Chinese rendering
    available somewhere and the document was built without reaching for it."""
    store, thread, task = work
    gap = "Salt robustness remains an evidence gap."
    label = "predicted percent hemolysis by concentration"
    store.save_item(thread, task, "evaluation", "候选评估 · pH 7.4", "fixture", {
        "schema": "studio_evaluation_v1", "environment_ph": 7.4,
        "summary": [{"candidate_id": "AMP-fixture-001", "length": 13, "charge": 5.0,
                     "charge_ph": 7.4, "mass_da": 1500.0}],
        "candidates": [{"candidate_id": "AMP-fixture-001",
                        "predictions": [{"prediction_type": label, "model_name": "m",
                                         "value": {"at_25_uM": 3.1}}],
                        "dossier": {"candidate_dossier": {
                            "critical_warnings": [gap],
                            "wetlab_evidence_gaps": [
                                "Measured hemolysis or cytotoxicity evidence is not attached to this candidate."],
                            "metric_sections": {"heuristic_risk_signals": [
                                {"label": "Deamidation review", "positions": [11],
                                 "reason": "Asn or Gln present."}]}}}}]})
    assemble_report(store, thread, task, "中文报告",
                    [{"heading": "目标", "content": "针对 MRSA 的设计。"}],
                    evaluation_id=store.snapshot(thread)["research_items"][0]["id"],
                    candidate_dispositions=[{"candidate_id": "AMP-fixture-001", "status": "selected",
                                             "reason": "作为示例保留。", "basis": "researcher_choice"}])
    content = store.snapshot(thread)["artifacts"][0]["content"]
    for english in (gap, label, "Measured hemolysis or cytotoxicity evidence", "Deamidation review",
                    "Asn or Gln present.", "Researcher records at the time this draft was saved"):
        assert english not in content, f"the assembled Chinese report still carries: {english}"
    assert "盐条件下的稳健性仍是证据缺项。" in content
    assert "脱酰胺审查（位点 11）：含 Asn 或 Gln。" in content


def test_an_english_report_is_not_translated(tmp_path):
    """localise() runs on the Chinese branch only. An English thread's report keeps the
    strings the English-reading researcher is meant to see."""
    store = StudioStore(tmp_path / "en.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design peptides for a topical wound formulation.", "en", [])
    store.start(task["id"])
    assemble_report(store, thread, task["id"], "English report",
                    [{"heading": "Objective", "content": "A planning fixture."}])
    content = store.snapshot(thread)["artifacts"][0]["content"]
    assert "Researcher decision record" in content
    assert not is_chinese(content)


def test_a_precedent_digest_names_its_axes_in_chinese_and_keeps_the_space():
    """Both halves of the same sentence: 涉及 surface adsorption was the vocabulary, and
    主流载体是wound dressing was the spacing."""
    from amp.formulation.precedent import PrecedentSurvey, _digest
    survey = PrecedentSurvey(matched=30, same_environment=12,
                             routes=[("wound dressing", 298)],
                             recurring_concerns=[("surface_adsorption", 9), ("carrier_compatibility", 4)],
                             reporting_activity_after_formulation=3)
    _english, chinese = _digest(survey)
    assert "主流载体是 wound dressing 298 篇" in chinese
    assert "表面吸附" in chinese and "载体相容性" in chinese
    assert "surface adsorption" not in chinese and "carrier compatibility" not in chinese
