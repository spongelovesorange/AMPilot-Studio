"""Names from real coating workflows must not turn generic prose into entities."""
import pytest

from studio.reference_peptides import _aliases, named_in
from studio.screening import _named_targets
from amp.tools.organism_classes import target_term_named
from amp.tools import predictors


def test_candidate_comparison_does_not_request_a_fungal_model(monkeypatch):
    context = ("Broad antibacterial feasibility, no specific pathogen. Generate 16 candidates "
               "and evaluate all candidates across identity and model endpoint validity.")
    assert not _named_targets(context)
    cards = [{"match_terms": ["candida"], "model_name": "fungal-test"}]
    monkeypatch.setattr(predictors, "_organism_cards", lambda: cards)
    assert predictors._organism_models_for(context) == []
    assert predictors._organism_models_for("Candida albicans") == cards


@pytest.mark.parametrize("text,term", [
    ("Candida albicans", "candida"), ("S. aureus coating", "s. aureus"),
    ("against Gram-negative bacteria", "gram-negative"), ("对白色念珠菌的作用", "白色念珠菌"),
    ("antifungal activity", "fungal"), ("anticandidal activity", "candida"),
])
def test_explicit_target_names_still_match(text, term):
    assert target_term_named(text, term)


@pytest.mark.parametrize("context", [
    "Broad antibacterial feasibility, with eventual recombinant production in standard non-pathogenic laboratory E. coli.",
    "E. coli is only the production host, not the antimicrobial target.",
    "Expression host: Escherichia coli. Broad antibacterial comparison.",
])
def test_production_host_is_not_an_antimicrobial_target(context, monkeypatch):
    assert _named_targets(context) == []
    cards = [{"match_terms": ["e. coli", "escherichia coli"]}]
    monkeypatch.setattr(predictors, "_organism_cards", lambda: cards)
    assert predictors._organism_models_for(context) == []
    assert predictors._organism_models_for(context + " Test against E. coli.") == cards


def test_generic_reference_categories_do_not_become_named_peptides():
    index = {"peptide": "variant", "bacteriocin": "subtilosin", "Pexiganan": "pex"}
    assert named_in("The peptide is a bacteriocin, unlike Pexiganan.", index) == [
        {"internal_id": "pex", "named_as": "Pexiganan"}]
    assert "Peptide" not in _aliases("Peptide [L6P9G13F16]")
    assert named_in("Peptide [L6P9G13F16]", {
        alias: "variant" for alias in _aliases("Peptide [L6P9G13F16]")})
    assert "DLP4" not in _aliases("Defensin-like peptide 4/DLP4 [K32G], ID13")
    assert "ID13" in _aliases("Defensin-like peptide 4/DLP4 [K32G], ID13")
    assert "NZX" in _aliases("Plectasin [D9S,M13I,K32R], NZX")


def test_report_prose_does_not_invent_a_catalog_reference(amp_catalog):
    assert named_in("Nisin is a bacteriocin. Compare peptide coating options for cheese.") == []


def test_plain_words_and_parent_names_do_not_name_a_variant():
    assert named_in('Call the supplier.', {'CaLL': 'hybrid'}) == []
    assert named_in('CaLL', {'CaLL': 'hybrid'})
    variant = 'SMAP-29 [P19A]'
    index = {alias: 'variant' for alias in _aliases(variant)}
    index['SMAP-29'] = 'parent'
    assert named_in('SMAP-29 orientation study.', index) == [{'internal_id': 'parent', 'named_as': 'SMAP-29'}]
    assert named_in(variant, index) == [{'internal_id': 'variant', 'named_as': variant}]
    assert named_in('SMAP-29 (1-18)', index) == []


def test_catalog_parent_resolves_without_substitution_evidence(amp_catalog):
    from studio.reference_peptides import by_id
    matches = named_in('SMAP-29 orientation study; call the supplier.')
    assert matches
    assert all('[P19A]' not in by_id(row['internal_id'])['name'] for row in matches)
    assert all(row['named_as'] != 'call' for row in matches)


@pytest.mark.parametrize("user_text", ["Help me select 2 candidates.", "帮我选两条候选。"])
def test_shortlist_card_respects_a_two_candidate_request(user_text):
    from test_the_shortlist_has_a_card_of_its_own import a_batch
    from studio.next_step import shortlist_question
    snapshot = a_batch()
    snapshot["messages"] = [{"role": "user", "text": user_text}]
    card = shortlist_question(snapshot, chinese=False)
    assert len(card["options"][0]["label"].split(" + ")) == 2
    assert "not a ranking" in card["recommendation"]
