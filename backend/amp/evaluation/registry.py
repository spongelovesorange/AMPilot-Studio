from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .schemas import EvidenceType


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    name: str
    category: str
    evidence_type: str
    unit: str | None
    method_id: str
    method_version: str
    display_priority: str
    profile: str
    conditions_schema: dict[str, Any] | None = None
    assumption_schema: dict[str, Any] | None = None
    expanded_feature_count: int = 1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


AA = tuple("ACDEFGHIKLMNPQRSTVWY")
PROPERTY_GROUPS: dict[str, set[str]] = {
    "tiny": set("ACGST"),
    "small": set("ABCDGNPSTV".replace("B", "")),
    "aliphatic": set("AVILMP"),
    "aromatic": set("FWY"),
    "nonpolar": set("AVILMFWYCPG"),
    "polar": set("STNQCY"),
    "charged": set("KRHDE"),
    "basic": set("KRH"),
    "acidic": set("DE"),
    "hydrophobic": set("AVILMFWYC"),
    "sulfur": set("CM"),
    "hydroxyl": set("STY"),
    "amide": set("NQ"),
    "beta_branched": set("VIT"),
    "helix_breaker": set("PG"),
}


def _definition(
    metric_id: str,
    name: str,
    category: str,
    evidence_type: EvidenceType,
    method_id: str,
    *,
    unit: str | None = None,
    method_version: str = "1.0.0",
    display_priority: str = "detail",
    profile: str = "FULL_DESCRIPTOR_V1",
    expanded_feature_count: int = 1,
) -> MetricDefinition:
    return MetricDefinition(
        metric_id=metric_id,
        name=name,
        category=category,
        evidence_type=evidence_type.value,
        unit=unit,
        method_id=method_id,
        method_version=method_version,
        display_priority=display_priority,
        profile=profile,
        conditions_schema={},
        assumption_schema={},
        expanded_feature_count=expanded_feature_count,
    )


def metric_definitions() -> list[MetricDefinition]:
    rows: list[MetricDefinition] = [
        _definition("candidate_id", "Candidate ID", "identity", EvidenceType.CALCULATED_EXACT, "canonical_candidate_identifier", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("sequence_hash", "Sequence hash", "identity", EvidenceType.CALCULATED_EXACT, "sha256_sequence_hash", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("chemistry_hash", "Chemistry hash", "identity", EvidenceType.CALCULATED_EXACT, "sha256_chemistry_hash", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("sequence_length", "Sequence length", "composition", EvidenceType.CALCULATED_EXACT, "residue_count", unit="aa", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("residue_alphabet", "Residue alphabet", "chemistry", EvidenceType.CALCULATED_EXACT, "candidate_chemistry_parser", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("n_terminus", "N terminus", "chemistry", EvidenceType.CALCULATED_EXACT, "candidate_chemistry_parser", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("c_terminus", "C terminus", "chemistry", EvidenceType.CALCULATED_EXACT, "candidate_chemistry_parser", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("chirality", "Chirality", "chemistry", EvidenceType.CALCULATED_EXACT, "candidate_chemistry_parser", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("molecular_weight_average", "Average molecular weight", "mass", EvidenceType.CALCULATED_METHOD_DEPENDENT, "residue_element_formula_average_mass", unit="Da", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("monoisotopic_mass", "Monoisotopic mass", "mass", EvidenceType.CALCULATED_METHOD_DEPENDENT, "residue_element_formula_monoisotopic_mass", unit="Da", display_priority="detail"),
        _definition("molecular_formula", "Molecular formula", "mass", EvidenceType.CALCULATED_METHOD_DEPENDENT, "residue_element_formula", display_priority="detail"),
        _definition("mz_z1", "Theoretical m/z z=1", "mass", EvidenceType.CALCULATED_METHOD_DEPENDENT, "monoisotopic_mass_plus_proton", unit="m/z", display_priority="detail"),
        _definition("mz_z2", "Theoretical m/z z=2", "mass", EvidenceType.CALCULATED_METHOD_DEPENDENT, "monoisotopic_mass_plus_proton", unit="m/z", display_priority="detail"),
        _definition("extinction_coefficient", "Theoretical extinction coefficient", "optical", EvidenceType.CALCULATED_METHOD_DEPENDENT, "pace_1995_molar_coefficients", unit="M-1 cm-1", display_priority="detail"),
        _definition("net_charge_ph_7_4", "Net charge at pH 7.4", "charge", EvidenceType.CALCULATED_METHOD_DEPENDENT, "biopython_bjellqvist_pka", unit="e", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("pI", "Isoelectric point", "charge", EvidenceType.CALCULATED_METHOD_DEPENDENT, "biopython_bjellqvist_pka", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("charge_density", "Charge density", "charge", EvidenceType.CALCULATED_METHOD_DEPENDENT, "biopython_bjellqvist_pka", unit="e/aa", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("gravy", "GRAVY", "hydrophobicity", EvidenceType.CALCULATED_METHOD_DEPENDENT, "kyte_doolittle_gravy", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("hydrophobic_moment_alpha", "Alpha hydrophobic moment", "amphipathicity", EvidenceType.CALCULATED_METHOD_DEPENDENT, "eisenberg_hydrophobic_moment", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("hydrophobic_moment_beta", "Beta hydrophobic moment", "amphipathicity", EvidenceType.CALCULATED_METHOD_DEPENDENT, "eisenberg_hydrophobic_moment", display_priority="detail"),
        _definition("boman_index", "Boman protein-interaction index", "hydrophobicity", EvidenceType.CALCULATED_METHOD_DEPENDENT, "boman_2003_protein_interaction_index", unit="kcal/mol", display_priority="detail"),
        _definition("aliphatic_index", "Aliphatic index", "hydrophobicity", EvidenceType.CALCULATED_METHOD_DEPENDENT, "ikai_1980_aliphatic_index", display_priority="detail"),
        _definition("aromaticity", "Aromaticity", "composition", EvidenceType.CALCULATED_EXACT, "residue_count", display_priority="detail"),
        _definition("sequence_complexity", "Sequence complexity", "complexity", EvidenceType.CALCULATED_EXACT, "normalized_shannon_entropy", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("longest_hydrophobic_stretch", "Longest hydrophobic stretch", "sequence_order", EvidenceType.CALCULATED_EXACT, "residue_run_scan", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("longest_charged_stretch", "Longest charged stretch", "sequence_order", EvidenceType.CALCULATED_EXACT, "residue_run_scan", display_priority="detail"),
        _definition("repeat_motif_scan", "Repeated motif scan", "complexity", EvidenceType.CALCULATED_EXACT, "kmer_repeat_scan", display_priority="detail"),
        _definition("protease_rule_map", "Protease rule map", "liability", EvidenceType.HEURISTIC, "simple_motif_cleavage_rules", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("oxidation_watch", "Oxidation-sensitive residue watch", "liability", EvidenceType.HEURISTIC, "chemical_liability_rules", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("deamidation_watch", "Deamidation watch", "liability", EvidenceType.HEURISTIC, "chemical_liability_rules", display_priority="detail"),
        _definition("aggregation_descriptor", "Aggregation descriptor", "developability", EvidenceType.CALCULATED_METHOD_DEPENDENT, "local_aggregation_heuristic", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("solubility_descriptor", "Solubility descriptor", "developability", EvidenceType.CALCULATED_METHOD_DEPENDENT, "local_solubility_heuristic", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("manufacturability_risk", "Manufacturability risk", "manufacturing", EvidenceType.HEURISTIC, "manufacturing_prescreen_rules", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("nearest_known_amp", "Nearest known AMP", "database_neighborhood", EvidenceType.DATABASE_REPORTED, "local_amp_datahub_similarity", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("novelty_status_local_index", "Novelty status in local index", "database_neighborhood", EvidenceType.DATABASE_REPORTED, "local_amp_datahub_similarity", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("amp_probability", "AMP probability", "prediction", EvidenceType.PREDICTED, "macrel_amp_classifier", display_priority="core", profile="WETLAB_CORE_V1"),
        # "Gram-negative probability" used to be declared here, as a core WETLAB_CORE_V1
        # metric, with method "configured_model_adapter". No code produced it and no code read
        # it: `target_specific_score`, the only field the summary would have filled it from, is
        # never written anywhere in the backend. The gram-negative evidence that does exist is
        # `mic_gram_negative_random_forest_baseline`, which predicts a MIC against that class
        # and is declared through the MIC metrics. A catalogue entry for a quantity nothing
        # computes is the same defect as the 9,838 phantom feature slots, one row wide.
        _definition("hemolysis_risk", "Hemolysis risk", "prediction", EvidenceType.PREDICTED, "local_hc50_regressor", display_priority="core", profile="WETLAB_CORE_V1"),
        # Named for the quantity, not for the field it is displayed in. It was
        # "General toxicity risk" via "configured_model_adapter", and both halves were wrong:
        # no external toxicity model is configured -- external_model_summary.configured is 0 --
        # and what produces the number is this repository's own cytotoxicity IC50 regressor,
        # 273 training rows, held-out R-squared -0.14, bounded into 0-1 as
        # 1 - min(IC50, 250)/250. General toxicity and mammalian cell cytotoxicity are
        # different questions, and ToxinPred 3.0, the published method for the first one, was
        # evaluated and rejected: it scores nisin, a food preservative, 0.70 Toxin. See
        # docs/measurement_provenance.md sections 11 and 15.
        _definition("mammalian_cytotoxicity_risk", "Mammalian cytotoxicity risk, from a bounded IC50", "prediction", EvidenceType.PREDICTED, "local_cytotoxicity_ic50_regressor", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("salt_retention_evidence", "Salt retention evidence", "evidence_gap", EvidenceType.UNKNOWN, "paired_salt_evidence_review", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("model_applicability", "Model applicability", "prediction", EvidenceType.PREDICTED, "model_router", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("model_disagreement", "Model disagreement", "prediction", EvidenceType.PREDICTED, "model_disagreement_detector", display_priority="core", profile="WETLAB_CORE_V1"),
        _definition("wetlab_evidence_gaps", "Wetlab evidence gaps", "review", EvidenceType.UNKNOWN, "evidence_gap_builder", display_priority="core", profile="WETLAB_CORE_V1"),
    ]
    for aa in AA:
        rows.append(_definition(f"aa_count_{aa}", f"{aa} count", "composition", EvidenceType.CALCULATED_EXACT, "residue_count", unit="count", profile="WETLAB_CORE_V1"))
        rows.append(_definition(f"aa_fraction_{aa}", f"{aa} fraction", "composition", EvidenceType.CALCULATED_EXACT, "residue_count", unit="fraction"))
    for group in PROPERTY_GROUPS:
        rows.append(_definition(f"group_count_{group}", f"{group} count", "composition", EvidenceType.CALCULATED_EXACT, "residue_group_count", unit="count"))
        rows.append(_definition(f"group_fraction_{group}", f"{group} fraction", "composition", EvidenceType.CALCULATED_EXACT, "residue_group_count", unit="fraction"))
    for ph in (2, 3, 4, 5, 6, 6.5, 7, 7.4, 8, 9, 10, 11, 12):
        rows.append(_definition(f"net_charge_ph_{str(ph).replace('.', '_')}", f"Net charge at pH {ph}", "charge_curve", EvidenceType.CALCULATED_METHOD_DEPENDENT, "biopython_bjellqvist_pka", unit="e"))
    # The ML feature bank used to be declared here: twelve families (AAC 20, DPC 400, TPC 8000,
    # CTD 147, autocorrelation 720, PseAAC 80, QSO 100, conjoint triad 343, Kidera 10, Atchley
    # 5, z-scale 5, VHSE 8) summing to 9,838 "expanded feature slots", which
    # profile_registry_summary reported and which reached 55 saved evaluations. Nothing
    # computed any of them: grep found ml_feature_family_ nowhere outside this file, and the
    # only consumer was a test asserting the advertised slot count was at least 9,000.
    #
    # What the trained models actually consume is FEATURE_NAMES, imported here rather than
    # restated, so this count cannot drift from the models again. A capability declared with
    # no implementation behind it is worse than an absent one: it is a claim, it was in the
    # saved record, and a reader had no way to tell it apart from the metrics around it.
    from amp.tools.predictor_training import FEATURE_NAMES
    for name in FEATURE_NAMES:
        rows.append(_definition(f"model_input_{name}", f"Model input: {name}", "model_input",
                                EvidenceType.CALCULATED_METHOD_DEPENDENT, "predictor_feature_vector",
                                display_priority="hidden", profile="MODEL_INPUT_V1"))
    return rows


def profile_registry_summary() -> dict[str, Any]:
    rows = metric_definitions()
    by_profile: dict[str, list[MetricDefinition]] = {}
    for row in rows:
        by_profile.setdefault(row.profile, []).append(row)
        if row.profile == "WETLAB_CORE_V1":
            by_profile.setdefault("FULL_DESCRIPTOR_V1", []).append(row)
    full_rows = [row for row in rows if row.profile in {"WETLAB_CORE_V1", "FULL_DESCRIPTOR_V1"}]
    by_profile["FULL_DESCRIPTOR_V1"] = full_rows
    return {
        "schema": "metric_registry_summary_v1",
        "profiles": {
            "WETLAB_CORE_V1": {
                "registered_metric_count": len(by_profile.get("WETLAB_CORE_V1", [])),
                "default_visible": True,
            },
            "FULL_DESCRIPTOR_V1": {
                "registered_metric_count": len(by_profile.get("FULL_DESCRIPTOR_V1", [])),
                "default_visible": False,
            },
            # Was ML_FEATURE_BANK_V1, advertising 12 families and 9,838 feature slots that
            # no code produced. This counts the vector the regressors are actually given.
            "MODEL_INPUT_V1": {
                "registered_feature_count": len(by_profile.get("MODEL_INPUT_V1", [])),
                "consumed_by": "the nine trained regressors, via predictor_training.FEATURE_NAMES",
                "default_visible": False,
            },
        },
        # What actually computes these, named so the summary agrees with the per-metric
        # `method` strings beside it. This said "aegis local lightweight engine until
        # pyteomics/RDKit adapters are configured" long after the charge path had moved to
        # Biopython: net charge and pI come from its Bjellqvist pKa model, and only the
        # average mass is still a local sum of free residue masses less one water per bond.
        # Naming a library that is not used and omitting the one that is understates a
        # dependency the results rest on, in the one field that calls itself canonical.
        # Each entry names the method the metric's own `method_id` names, so the two cannot
        # drift. Three of these used to read `aegis_*`: the mass is the exact formula and the
        # charge is Biopython's, and calling either a proxy tells a reader to distrust a number
        # that deserves trust. `a_method_id_says_proxy_only_where_the_method_is_one` holds this.
        "canonical_implementations": {
            "charge_and_pi": "biopython_bjellqvist_pka -- Biopython ProteinAnalysis / "
                             "IsoelectricPoint, Bjellqvist pKa model over ionisable side "
                             "chains and free termini",
            # This said `residue_mass_sum_less_water_per_bond` for the average mass, the m/z
            # values and (as `mass_adapter`) the monoisotopic mass. No such implementation
            # exists anywhere in the backend, and never did: masses are summed from per-residue
            # element formulas. The m/z claim was the one that could mislead -- it named an
            # average-mass method while the code uses the monoisotopic mass, and on a 3 kDa
            # peptide those differ by 1.7 Da, which at z=1 is the difference between finding
            # your peak and not.
            # Two masses, two states, and the earlier wording here claimed the second one's
            # correction for the first. The displayed mass is the reduced linear form: it does
            # NOT subtract 2H per disulfide or apply a C-terminal amide, deliberately, because
            # the section it lives in is sequence-only. For a three-disulfide defensin that is
            # 6.047 Da above the bonded form, and the m/z is off by 6.047/z. The corrected
            # number is in `chemistry_dependent`, which runs only when the chemistry record is
            # complete, and `disulfide_mass_shift` carries the delta either way.
            "mass": "residue_element_formula -- per-residue element formulas summed, plus one "
                    "H2O for the free termini; residue_element_formula_average_mass and "
                    "residue_element_formula_monoisotopic_mass multiply those element counts by "
                    "the IUPAC standard atomic weights and the CIAAW monoisotopic isotope "
                    "masses respectively. The displayed mass is the REDUCED LINEAR form. The "
                    "bonded, amidated form -- minus 2H per declared disulfide, minus 0.984 Da "
                    "for a C-terminal amide -- is exact_formula / monoisotopic_mass / "
                    "average_mass under chemistry_dependent",
            "theoretical_mz": "monoisotopic_mass_plus_proton -- the monoisotopic neutral mass "
                              "plus z protons, divided by z, from the reduced linear mass; "
                              "subtract the declared disulfide and amide shifts before using it "
                              "as an analytical target",
            "hydrophobic_moment": "eisenberg_hydrophobic_moment -- Eisenberg's moment on his "
                                  "normalised consensus scale, maximum over an 11-residue "
                                  "window, via modlAMP; computed at 100 degrees for the helical "
                                  "angle and 180 for the strand angle",
            "aliphatic_index": "ikai_1980_aliphatic_index -- Ikai (1980), "
                               "A% + 2.9*V% + 3.9*(I%+L%)",
            "gravy": "kyte_doolittle_gravy -- mean Kyte-Doolittle hydropathy",
            "extinction_coefficient": "pace_1995_molar_coefficients -- Trp 5500, Tyr 1490, "
                                      "cystine 125 M-1 cm-1, as ExPASy ProtParam uses",
            "sequence_counts": "locked canonical sequence residue counter",
            # Named one at a time. "independent adapter contract" described the plumbing and
            # left the reader no way to tell a peer-reviewed program from a 273-row regressor
            # trained here, which is the only distinction that matters when reading a
            # prediction.
            "model_predictions": "macrel_amp_classifier -- Macrel, published (PeerJ 2020;8:"
                                 "e10555), MIT, run as a subprocess; local_hc50_regressor and "
                                 "local_cytotoxicity_ic50_regressor -- trained in this "
                                 "repository, held-out figures in their model cards; no "
                                 "simulated outputs in any of them",
            # Named heuristics, declared as such. No published method is being claimed, and
            # no published threshold applies to them. See docs/measurement_provenance.md.
            "local_heuristics": "local_composition_binding_heuristic, local_solubility_heuristic, "
                                "local_aggregation_heuristic "
                                "-- constants or scales chosen here, not a published index; no "
                                "published threshold applies to them",
        },
    }


def metric_catalog_rows() -> list[dict[str, Any]]:
    return [row.to_dict() for row in metric_definitions()]
