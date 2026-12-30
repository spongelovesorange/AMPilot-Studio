"""The formulation step has to answer "who has done this, and what happened".

The review it replaces opened with per-candidate risk categories that were
identical for every candidate, and its literature search scored records against
`claim` -- a templated sentence carried by every one of the 17,038 indexed cards,
so relevance ranking was scoring boilerplate against boilerplate.

Two properties matter here and are tested rather than assumed: a survey for one
use environment must not be a survey for another, and a paper about a catheter
must never be counted as precedent for an eye.
"""
import json

import pytest

from amp.formulation.matrices import PROFILES, matrices_for
from amp.formulation.precedent import survey_precedent


def card(evidence_id, title, snippet="", carriers=(), concerns=(), effects=(),
         year="2025", doi="", contexts=()):
    return {
        "evidence_id": evidence_id,
        # Every real literature card carries this same templated sentence.
        "claim": "Literature metadata record discusses AMP formulation, carrier, delivery, or material-context evidence.",
        "paper_title": title, "evidence_snippet": snippet,
        "carrier_or_matrix_terms": list(carriers), "concern_tags": list(concerns),
        "effect_tags": list(effects), "application_contexts": list(contexts),
        "publication_year": year, "doi": doi, "pmid": "", "source_url": "https://example.invalid/" + evidence_id,
        "formulation_type": "coating",
    }


LENS = card("lens-1", "Antimicrobial peptide coated contact lenses reduce Pseudomonas keratitis",
            "Mel4 coated lenses were worn overnight and antibacterial activity was measured.",
            carriers=("coating", "contact lens"), concerns=("surface_adsorption", "stability_context"),
            effects=("activity_after_formulation",), doi="10.1/lens1", contexts=("surface_coating",))
LENS_2 = card("lens-2", "Peptoid immobilisation on soft contact lenses and bacterial adhesion",
              "Covalent immobilisation strategies were compared for reducing P. aeruginosa adhesion.",
              carriers=("coating", "contact lens"), concerns=("surface_adsorption",), doi="10.1/lens2")
CATHETER = card("cath-1", "Antimicrobial peptides covalently grafted onto urinary catheters",
                "Covalent grafting reduced biofilm on catheter surfaces.",
                carriers=("coating", "catheter"), concerns=("matrix_binding",), doi="10.1/cath1")
WOUND = card("wound-1", "Alginate hydrogel dressing loaded with an antimicrobial peptide",
             "Sustained release from an alginate wound dressing was characterised.",
             carriers=("hydrogel", "wound dressing", "alginate"), concerns=("release_profile", "matrix_binding"),
             effects=("reported_release",), doi="10.1/wound1", contexts=("wound",))
OFF_TOPIC = card("lube-1", "Ocular bio-lubricating materials for dry eye syndrome",
                 "Boundary lubrication by adsorbed mucins and lipids in the tear film.",
                 carriers=("coating", "contact lens"), doi="10.1/lube1")
# The same lens study indexed twice, which the real index does.
LENS_DUPLICATE = {**LENS, "evidence_id": "lens-1-again"}


@pytest.fixture
def index(tmp_path):
    path = tmp_path / "formulation_evidence.json"
    path.write_text(json.dumps([LENS, LENS_2, LENS_DUPLICATE, CATHETER, WOUND, OFF_TOPIC]), encoding="utf-8")
    return path


def test_a_catheter_study_is_not_precedent_for_an_eye(index):
    """`matched` is what a researcher reads as "this route has been walked N times"."""
    lens_text = "covalent immobilization of antimicrobial peptides on a contact lens surface"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    titles = [record.title for record in survey.closest if record.same_environment]
    assert any("contact lens" in title.lower() for title in titles)
    assert not any("catheter" in title.lower() for title in titles)
    # The catheter work is still counted and offered, as the same technique elsewhere.
    assert survey.related_technique >= 1
    assert survey.same_environment < survey.same_environment + survey.related_technique


def test_the_same_paper_indexed_twice_is_one_precedent(index):
    lens_text = "contact lens coating"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    ids = [record.evidence_id for record in survey.closest]
    assert len(ids) == len(set(ids))
    dois = [record.doi for record in survey.closest if record.doi]
    assert len(dois) == len(set(dois))


def test_a_lubricant_review_that_merely_mentions_lenses_is_left_out(index):
    lens_text = "contact lens antimicrobial coating"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    assert not any("lubricating" in record.title.lower() for record in survey.closest)


def test_changing_the_use_environment_changes_the_survey(index):
    """The property that makes this a formulation step rather than a label.

    If a wound dressing and a lens coating return the same carriers, the same
    recurring concerns and the same papers, then the environment is decorative
    and the review is not considering the formulation at all.
    """
    lens_text = "antimicrobial peptide immobilised on a contact lens"
    wound_text = "antimicrobial peptide alginate hydrogel dressing for an infected wound"
    lens = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text), path=index)
    wound = survey_precedent("wound", wound_text, matrices_for("wound", wound_text), path=index)

    assert {name for name, _ in lens.routes} != {name for name, _ in wound.routes}
    assert [r.evidence_id for r in lens.closest] != [r.evidence_id for r in wound.closest]
    assert any("contact lens" in name for name, _ in lens.routes)
    assert any("wound dressing" in name or "alginate" in name for name, _ in wound.routes)


def test_papers_reporting_an_outcome_are_counted_apart_from_papers_using_the_route(index):
    """The `activity_after_formulation` tag is sparse in the real index.

    Merging "has been used for this" with "reported that it still worked" would
    turn a tagging gap into a claim about the literature.
    """
    lens_text = "contact lens antimicrobial peptide coating"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    assert survey.reporting_activity_after_formulation < survey.same_environment
    assert "read the closest few" in survey.coverage_note_en
    # Same-environment work leads the list; related technique fills in behind it.
    leading = [r.same_environment for r in survey.closest]
    assert leading == sorted(leading, reverse=True)
    flagged = [r for r in survey.closest if r.reports_activity_after_formulation]
    assert flagged and flagged[0].title.startswith("Antimicrobial peptide coated contact lenses")


def test_an_absent_index_says_so_instead_of_returning_an_empty_survey(tmp_path):
    survey = survey_precedent("surface_coating", "contact lens", (), path=tmp_path / "missing.json")
    assert survey.matched == 0
    assert "no precedent" in survey.coverage_note_en.lower()
    assert survey.coverage_note_zh


def test_a_matrix_carries_measured_conditions_with_their_source():
    """The numbers are the point: 0.3 mM divalent in tears against 1-2 mM in serum
    is what decides whether cation antagonism leads or trails."""
    tears, serum = PROFILES["tear_film"], PROFILES["serum"]
    assert tears.divalent_mM < serum.divalent_mM / 2
    assert tears.dominant_stressors[0] == "anionic_protein_masking"
    assert serum.dominant_stressors[0] == "protein_binding"
    assert tears.dominant_stressors != serum.dominant_stressors
    for profile in PROFILES.values():
        assert profile.conditions, profile.key
        for condition in profile.conditions:
            assert condition.source and condition.value, (profile.key, condition.name_en)


def test_the_researchers_own_words_pick_the_matrix_the_enum_cannot():
    """`surface_coating` covers both an eye and a catheter; they are not alike."""
    ocular = matrices_for("surface_coating", "AMP coating for a soft contact lens")
    plain = matrices_for("surface_coating", "")
    assert "tear_film" in [m.key for m in ocular]
    assert "tear_film" not in [m.key for m in plain]


def test_the_survey_opens_with_a_reading_not_with_eight_abstracts(index):
    """The card handed a researcher eight abstracts and left the reduction to them.

    The counts already contain the reading: how travelled the route is, which
    carriers dominate, what the work keeps going wrong on, and how little of it
    carries an outcome tag.
    """
    lens_text = "antimicrobial peptide immobilised on a contact lens"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    assert survey.digest_zh and survey.digest_en
    assert "同一使用环境" in survey.digest_zh
    assert "contact lens" in survey.digest_zh
    # The outcome count is stated as a property of the tagging, never as a verdict.
    assert "不是说其余的都失败了" in survey.digest_zh
    assert "sparsely the index was tagged" in survey.digest_en


def test_a_record_says_whether_its_passage_can_actually_be_opened(index):
    """The indexed cards hold a title and an abstract opening; the research corpus
    holds passages. Offering "read the passage" for a record that has none would
    be a link to nothing."""
    lens_text = "contact lens antimicrobial coating"
    readable = {"doi:10.1/lens1": "s_abcdef123456"}
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index, readable=readable)
    by_doi = {record.doi: record for record in survey.closest}
    assert by_doi["10.1/lens1"].source_id == "s_abcdef123456"
    assert by_doi["10.1/lens2"].source_id == ""


def test_no_readable_map_leaves_every_record_honest(index):
    lens_text = "contact lens antimicrobial coating"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    assert all(record.source_id == "" for record in survey.closest)


ITALIC = card("ital-1", "Esc peptides against <i>Pseudomonas aeruginosa</i>-induced ocular surface infections",
              "Frog skin peptides &amp; contact lens coatings.",
              carriers=("coating", "contact lens"), concerns=("surface_adsorption",), doi="10.1/ital1")


def test_markup_in_an_indexed_title_does_not_reach_the_reader(tmp_path):
    """PubMed italicises species names inline and the index kept the markup, so a
    card displayed the characters `<i>Pseudomonas aeruginosa</i>`."""
    path = tmp_path / "evidence.json"
    path.write_text(json.dumps([ITALIC]), encoding="utf-8")
    survey = survey_precedent("surface_coating", "contact lens coating",
                              matrices_for("surface_coating", "contact lens coating"), path=path)
    record = survey.closest[0]
    assert "<i>" not in record.title and "</i>" not in record.title
    assert "Pseudomonas aeruginosa-induced" in record.title
    assert "&amp;" not in record.snippet and "&" in record.snippet


def test_a_record_says_what_it_establishes_without_inventing_a_conclusion(index):
    """Expanding a row used to show only the abstract's opening sentence.

    Most of these records are metadata: a title, that opening, and tags. The
    paper's formulation conclusion is not in there, and writing one from a title
    would be invention -- so the line states the carrier, the concerns the work
    touches and whether an outcome was tagged, and nothing more.
    """
    lens_text = "contact lens antimicrobial coating"
    survey = survey_precedent("surface_coating", lens_text, matrices_for("surface_coating", lens_text),
                              path=index)
    tagged = next(r for r in survey.closest if r.reports_activity_after_formulation)
    plain = next(r for r in survey.closest if not r.reports_activity_after_formulation)
    assert "用了 coating、contact lens" in tagged.summary_zh
    assert "报告了制剂后的活性" in tagged.summary_zh
    assert "只按载体入库，没有结果标注" in plain.summary_zh
    # It never claims a finding the record does not contain.
    for record in survey.closest:
        assert "结论" not in record.summary_zh
