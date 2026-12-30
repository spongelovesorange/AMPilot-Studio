"""The instrument before the measurement.

`tools/measure_deliverable_language.py` is the only evidence that the English left in a
Chinese report went down, so it has to be wrong in no direction that flatters the fix. Its
first version was: the `identifier` exemption was a regex over the whole fragment,
`^[A-Za-z0-9_.:/#·\\- ]+$`, and "Salt robustness remains an evidence gap." is made entirely
of letters, spaces and a full stop -- so the headline leak it exists to count was exempted
by the rule meant to excuse record IDs. The meter read 21 instead of 40.

These pin the four judgements the number rests on: what counts as English, what does not
count because it is mixed, what is exempt, and which source a fragment is filed under.
"""
import importlib.util
import pathlib

import pytest

ROOT = next(parent for parent in pathlib.Path(__file__).resolve().parents
            if (parent / "pyproject.toml").exists())


def _meter():
    spec = importlib.util.spec_from_file_location(
        "measure_deliverable_language", ROOT / "tools" / "measure_deliverable_language.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


meter = _meter()


def leaks(markdown):
    return [f for f in meter.measure({"report": [markdown]}) if not f["exempt"]]


def test_a_chinese_report_reads_zero():
    report = "# 设计报告\n\n## 1. 目标与约束\n\n本轮针对 MRSA 设计 16 条候选，全部为计算预测，不是实测值。\n"
    assert leaks(report) == []


def test_an_english_sentence_in_a_chinese_report_is_counted():
    report = "# 设计报告\n\n## 9. 局限\n\nSalt robustness remains an evidence gap.\n"
    assert [f["fragment"] for f in leaks(report)] == ["Salt robustness remains an evidence gap."]


def test_a_chinese_sentence_naming_an_english_term_is_not_counted():
    # The target is the passage a Chinese reader cannot read at all. "GRAVY 为 0.42，低于
    # 本批中位数" is how this is written and translating the term would be wrong.
    report = "# 报告\n\n候选的 GRAVY 为 0.42，Eisenberg hydrophobic moment 为 0.31，均为计算值。\n"
    assert leaks(report) == []


def test_the_identifier_exemption_does_not_excuse_prose():
    """The bug that made the first measurement read 21 instead of 40.

    Every token here is letters and a full stop, which the old whole-fragment regex
    accepted as an identifier. An identifier has to be identifier-shaped token by token.
    """
    prose = "Measured hemolysis or cytotoxicity evidence is not attached to this candidate."
    assert meter.exemption_for(prose) is None
    assert len(leaks(f"# 报告\n\n{prose}\n")) == 1


@pytest.mark.parametrize("fragment", [
    "AMP-5ca4ef-012 mic_random_forest_baseline hc50_random_forest_baseline 93.840",
    "research_05c227cc89914e79954e research_987d4bf953f84aaca7b4 AMP-5ca4ef-002",
])
def test_a_run_of_identifiers_is_exempt(fragment):
    assert meter.exemption_for(fragment) == "identifier"


def test_a_published_title_keeps_its_own_language():
    footnote = "- [Application of Antimicrobial Peptides in Wound Dressings.](source:s_13177b62f259)"
    assert meter.exemption_for(footnote) == "published_title"


def test_the_section_decides_who_wrote_the_sentence():
    """A server string and the model's own prose need different fixes, so they are
    counted apart. Nothing in the words tells them apart; the heading does."""
    report = ("# 报告\n\n## 来源与阅读范围\n\n"
              "- Only the returned passages were reviewed here.\n"
              "\n## 待解决的问题\n\n"
              "- Whether the candidate can support a real recombinant expression construct.\n")
    filed = {f["source"] for f in leaks(report)}
    assert filed == {"source_footnote", "model_prose"}


def test_clauses_joined_into_one_table_cell_are_counted_apart():
    """Four separate failures of the same kind arrive in one cell joined by '; '. Counting
    the cell once reported a quarter of the work left to do."""
    row = ("# 报告\n\n| 候选 | 风险 |\n| --- | --- |\n"
           "| AMP-5ca4ef-012 | Salt robustness remains an evidence gap.; "
           "Measured hemolysis evidence is not attached to this candidate.; "
           "Salt-condition activity is not validated by this evaluation. |\n")
    assert len(leaks(row)) == 3
