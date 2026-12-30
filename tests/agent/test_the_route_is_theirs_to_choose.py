"""Synthesis or expression is asked, not decided.

Reported as 化学合成还是重组这个问题呢, after several runs where the route was chosen for
the researcher -- one of them wrote 我现在不要化学合成我要重组 four minutes after reading a
handoff that had already settled on synthesis.

Only the screening stage carried a question. Every other stage the model reached it simply
did, so the production route was picked and written into the handoff. The route is not a
preference: it decides whether the handoff is an order form or a construct, what the lead
time is, and what can be made at all. By the proactive-agent criterion -- a question is
worth asking when its answer moves the downstream decision -- this is the clearest case in
the whole pipeline, and 要我直接往下做吗 was the weakest.

The options carry this batch's own chemistry, the way the screening question carries its
own distribution. Three facts decide most of it and all three are already computed:
length, whether anything is outside what a ribosome can make, and how cationic these are.
The claims about the host come from the AMP production literature -- cationic AMPs are
toxic to E. coli and degraded by its proteases, which is what fusion partners are for, and
expression is the cheaper route at scale and for highly cationic peptides that aggregate
during synthesis. Nothing here predicts a yield.
"""
import pytest

from studio.next_step import production_question, _chemistry_of_the_chosen


def evaluation(count=3, longest=22, charge=7.0, **chemistry):
    base = {"canonical_sequence": "[sequence retained locally]",
            "residue_alphabet": "standard_amino_acids", "chirality": "L_amino_acids",
            "cyclization": "linear", "disulfide_bonds": [], "modifications": [], **chemistry}
    return {"research_items": [{"id": "research_anevaluation", "kind": "evaluation", "payload": {
        "summary": [{"candidate_id": f"AMP-x-{n:03d}", "length": longest - n,
                     "net_charge_at_ph_7_4": charge - n} for n in range(count)],
        "candidates": [{"candidate_id": f"AMP-x-{n:03d}",
                        "dossier": {"candidate_dossier": {"candidate_chemistry": base}}}
                       for n in range(count)]}}]}


def test_the_stage_asks_instead_of_deciding():
    question = production_question(evaluation())
    assert question and "化学合成还是重组表达" in question["question"]
    assert [option["label"] for option in question["options"]] == [
        "化学合成", "重组表达（E. coli）", "先不定，两条都留着"]


def test_each_option_says_what_it_means_for_these_candidates():
    """A route comparison in the abstract is something the researcher has to look up; one
    carrying this batch's own numbers is a choice they can make."""
    question = production_question(evaluation(longest=22, charge=7.0))
    synthesis = question["options"][0]["description"]
    assert "22 aa" in synthesis and "+7.0" in synthesis
    assert "聚集" in synthesis, 'a highly cationic batch is harder to synthesise, and it says so'


def test_a_modest_charge_does_not_get_the_aggregation_caveat():
    synthesis = production_question(evaluation(charge=3.0))["options"][0]["description"]
    assert "聚集" not in synthesis


def test_the_host_cost_of_expression_is_stated():
    """Not a yield prediction: what the fusion partner is for, and that cleavage leaves a
    scar, which is the thing a researcher finds out late."""
    expression = production_question(evaluation())["options"][1]["description"]
    assert "有毒" in expression and "蛋白酶" in expression
    assert "融合" in expression and "痕" in expression


@pytest.mark.parametrize("impossible", [
    {"residue_alphabet": "contains_non_standard"},
    {"chirality": "D_amino_acids"},
    {"cyclization": "head_to_tail"},
    {"modifications": ["C-terminal amidation"]},
])
def test_expression_is_ruled_out_when_a_ribosome_cannot_make_it(impossible):
    """A D-amino acid or an amidated terminus is not a trade-off, it is a fact. Offering
    expression there would be offering something that does not exist."""
    question = production_question(evaluation(**impossible))
    assert "核糖体做不出来" in question["options"][1]["description"]
    assert "只能走化学合成" in question["recommendation"]


def test_leaving_it_open_is_one_of_the_options():
    """Undecided is a real answer here -- the handoff records it as undecided rather than
    letting something downstream assume a route."""
    assert "未定" in production_question(evaluation())["options"][2]["description"]


def test_with_no_evaluation_there_is_no_question():
    assert production_question({"research_items": []}) is None
    assert _chemistry_of_the_chosen({"research_items": []}) is None


def test_the_english_question_carries_the_same_facts():
    question = production_question(evaluation(longest=24, charge=9.0), chinese=False)
    assert "24 aa" in question["options"][0]["description"]
    assert "toxic to E. coli" in question["options"][1]["description"]
    assert "order form" in question["why_it_matters"] and "construct" in question["why_it_matters"]


def a_pipeline_where_production_is_next():
    """Everything before the production route done, so that stage is what comes next."""
    from studio.pipeline import STAGES
    done = {"scenario", "precedent", "constraints", "generation", "characterization",
            "screening", "shortlist", "environment", "formulation", "assay_conditions"}
    return [{"key": s.key, "applicable": True, "done": s.key in done,
             "name_zh": s.name_zh, "name_en": s.name_en,
             "gives_zh": s.gives_zh, "gives_en": s.gives_en} for s in STAGES]


def test_the_production_stage_reaches_the_question_and_says_it_needs_them():
    """The wiring. Only screening set needs_the_researcher, which is exactly why nothing
    asked about the route -- the stage was reached and had nothing to say."""
    from studio.next_step import next_step
    step = next_step(evaluation(), pipeline=a_pipeline_where_production_is_next())
    assert step and step["key"] == "production"
    assert step["needs_the_researcher"] is True
    assert "化学合成还是重组表达" in step["question"]
    assert len(step["options"]) == 3 and step["recommendation"]


def test_a_stage_with_no_question_of_its_own_still_says_it_does_not_need_them():
    """The flag has to stay honest for the stages that genuinely do not carry one, or the
    line that names the next step starts asking permission again."""
    from studio.next_step import next_step
    from studio.pipeline import STAGES
    done = {"scenario", "precedent", "constraints", "generation", "characterization",
            "screening", "shortlist", "environment"}
    pipeline = [{"key": s.key, "applicable": True, "done": s.key in done,
                 "name_zh": s.name_zh, "name_en": s.name_en,
                 "gives_zh": s.gives_zh, "gives_en": s.gives_en} for s in STAGES]
    step = next_step(evaluation(), pipeline=pipeline)
    assert step["key"] == "formulation" and step["needs_the_researcher"] is False
