"""A metric's `method_id` is a provenance claim, and it has to be the true one.

Three of these read `aegis_*_proxy` or `aegis_*_engine` while computing the published method
exactly: the charge and pI are Biopython's Bjellqvist model, the aliphatic index is Ikai's
formula, and the hydrophobic moment is Eisenberg's. "Proxy" tells a reader to distrust a
number that deserves trust, which is as much a provenance defect as the reverse -- and the
reverse is here too: the Boman-like index shares a published index's name while computing
constants chosen in this repository, whose thresholds therefore do not apply.

A third form slipped past both checks for longer than either: `*_adapter`. `mass_adapter`,
`formula_adapter` and `configured_model_adapter` each name a plumbing layer rather than a
method, which is the same emptiness `proxy` and `aegis_` were banned for. Worse, the mass
entries were not merely empty but wrong -- the registry named a residue-mass sum that exists
nowhere in the backend, and named it for the m/z values too, where the code uses the
monoisotopic mass and the two differ by 1.7 Da on a 3 kDa peptide.

See docs/measurement_provenance.md for the line-by-line audit this locks in.
"""
import pytest

from amp.evaluation.registry import metric_catalog_rows, metric_definitions

# Every metric whose method is a local heuristic rather than a published method. Adding to this
# list is a decision about what the software claims, which is why it is written down here.
HEURISTIC_METHOD_IDS = {
    "local_composition_binding_heuristic",    # Boman-like index: constants chosen here
    "local_solubility_heuristic",             # no adoptable offline published method
    "local_aggregation_heuristic",            # no adoptable offline published method
    "simple_motif_cleavage_rules",
    "chemical_liability_rules",
    "manufacturing_prescreen_rules",
}

# The method named, for the metrics whose implementation was checked against the publication.
PUBLISHED = {
    "residue_element_formula",
    "residue_element_formula_average_mass",
    "residue_element_formula_monoisotopic_mass",
    "monoisotopic_mass_plus_proton",
    "biopython_bjellqvist_pka",
    "ikai_1980_aliphatic_index",
    "kyte_doolittle_gravy",
    "pace_1995_molar_coefficients",
    "eisenberg_hydrophobic_moment",
    "macrel_amp_classifier",
}


def method_ids():
    return {row["method_id"] for row in metric_catalog_rows()}


def test_no_method_id_is_a_provenance_free_label():
    """`proxy` and the `aegis_` product prefix both say "something computed this" and nothing
    about what. Three metrics carried them while computing the published method exactly, and
    one exact identity lock carried the prefix for no reason at all. A method_id names a method
    or it names a declared local heuristic; there is no third option."""
    unnamed = sorted(name for name in method_ids()
                     if "proxy" in name or name.startswith("aegis_")
                     or name.endswith("_adapter"))
    assert not unnamed, f"these name no method: {unnamed}"


def test_every_local_heuristic_is_declared_as_one():
    """The reverse direction. A heuristic that quietly loses its declaration starts reading as
    a measurement, which is how the Boman-like index came to carry published thresholds."""
    declared = HEURISTIC_METHOD_IDS & method_ids()
    assert declared, "no local heuristic is registered any more -- update this test with the change"
    for name in sorted(declared):
        assert "heuristic" in name or "rules" in name or "whole_sequence" in name, (
            f"{name} is declared a local heuristic but does not say so in its name")


def test_the_published_methods_are_still_named_after_their_publication():
    present = method_ids()
    missing = sorted(name for name in PUBLISHED if name not in present)
    assert not missing, f"a verified method lost its name: {missing}"


def test_no_metric_claims_a_published_index_it_does_not_compute():
    """The Boman index is a sum of Radzicka-Wolfenden transfer free energies over residue
    count, in kcal/mol. This repository computes a composition score with local constants, so
    the metric may not be called `boman_index` outright -- the name is what carries the
    published thresholds (>2.48, <1) that do not apply."""
    for row in metric_catalog_rows():
        if row["method_id"] in HEURISTIC_METHOD_IDS:
            assert row["metric_id"] != "boman_index", (
                "a local heuristic is named exactly after the published index")


def test_the_implementation_note_names_the_same_methods_as_the_metrics():
    """One quantity, one named method -- said once and read in both places. The note used to
    describe Biopython while the metric beside it said `aegis_charge_engine`."""
    from amp.evaluation.registry import profile_registry_summary

    note = profile_registry_summary()["canonical_implementations"]
    said = " ".join(str(value) for value in note.values())
    for name in PUBLISHED:
        assert name in said, f"{name} is not named in canonical_implementations"
    for name in sorted(HEURISTIC_METHOD_IDS & method_ids()):
        if name.endswith("_rules"):
            continue   # the rule maps are their own evidence class, declared there
        assert name in said, f"{name} is not declared as a local heuristic"


def test_every_metric_has_a_method_id_at_all():
    blank = [row["metric_id"] for row in metric_catalog_rows() if not str(row["method_id"]).strip()]
    assert not blank, f"no provenance recorded for: {blank}"


def test_the_registry_cannot_advertise_a_metric_nothing_produces():
    """The registry's counts travel in every saved evaluation, so a declaration is a claim.

    It declared twelve ML descriptor families -- AAC 20, DPC 400, TPC 8000, CTD 147,
    autocorrelation 720, PseAAC 80, QSO 100, conjoint triad 343, Kidera 10, Atchley 5,
    z-scale 5, VHSE 8 -- and summed them into `expanded_feature_slots: 9838`, which
    profile_registry_summary() reported and which reached 55 saved evaluations. No code
    computed any of them; `ml_feature_family_` appeared nowhere outside registry.py. The one
    consumer was a test asserting the advertised total was at least 9,000, so the claim had a
    guard holding it up rather than one checking it.

    What the models consume is predictor_training.FEATURE_NAMES, and the profile is now that
    list, read from it rather than restated, so the two cannot come apart again.
    """
    from amp.evaluation.registry import profile_registry_summary
    from amp.tools.predictor_training import FEATURE_NAMES

    profiles = profile_registry_summary()["profiles"]
    assert "ML_FEATURE_BANK_V1" not in profiles, "the phantom feature bank is back"
    assert profiles["MODEL_INPUT_V1"]["registered_feature_count"] == len(FEATURE_NAMES)

    declared = {row["metric_id"] for row in metric_catalog_rows()}
    for name in FEATURE_NAMES:
        assert f"model_input_{name}" in declared, f"{name} feeds the models and is not declared"
    assert not [m for m in declared if m.startswith("ml_feature_family_")]


def test_no_profile_counts_feature_slots_at_all():
    """`expanded_feature_slots` was the field that carried the overclaim: a number with no
    unit, no producer and no reader except the test that pinned it. Nothing should reintroduce
    a count of capacity rather than of things produced."""
    import json

    from amp.evaluation.registry import profile_registry_summary

    said = json.dumps(profile_registry_summary())
    assert "expanded_feature_slots" not in said
    assert "registered_family_count" not in said
