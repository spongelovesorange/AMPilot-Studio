from __future__ import annotations

from .schemas import EvidenceLevel, FormulationEvidenceCard, FormulationType, SourceType


def curated_formulation_seed_cards() -> list[FormulationEvidenceCard]:
    """Offline formulation evidence categories for first-run use.

    These cards are deliberately high-level review prompts. They are not paper
    claims, formulation recipes, or compatibility predictions.
    """

    base = {
        "source_type": SourceType.USER_NOTE,
        "source_name": "AMPilot curated offline seed",
        "source_url": "seed://formulation/offline-curated-seed-v1",
        "license": "project_internal_metadata",
        "provenance": "AMPilot formulation seed evidence v1",
        "evidence_level": EvidenceLevel.HEURISTIC,
        "assay_context": "review category only; not an executable formulation recommendation",
    }
    return [
        FormulationEvidenceCard(
            evidence_id="seed-form-hydrogel-release",
            claim="Hydrogel or dressing matrices can change local exposure, apparent activity, and release interpretation for AMPs.",
            formulation_type=FormulationType.HYDROGEL,
            limitation="General review category only; no candidate or matrix compatibility is established.",
            use_in_decision="Flag hydrogel/wound scenarios for release, matrix compatibility, and activity interpretation review.",
            url_or_ref="seed://formulation/hydrogel-release-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-surface-adsorption",
            claim="Surface coating or material contexts require review of adsorption, immobilization, release, and surface-retained activity caveats.",
            formulation_type=FormulationType.COATING,
            limitation="General review category only; no surface or material performance is established.",
            use_in_decision="Add surface adsorption and release uncertainty to candidate triage.",
            url_or_ref="seed://formulation/surface-adsorption-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-liposome-carrier",
            claim="Carrier systems such as liposomes can alter peptide availability, toxicity interpretation, and release uncertainty.",
            formulation_type=FormulationType.LIPOSOME,
            limitation="General review category only; no carrier compatibility is established.",
            use_in_decision="Require carrier compatibility and release review when liposome contexts are present.",
            url_or_ref="seed://formulation/liposome-carrier-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-nanoparticle-carrier",
            claim="Nanoparticle carrier contexts can change apparent peptide availability and complicate toxicity attribution.",
            formulation_type=FormulationType.NANOPARTICLE,
            limitation="General review category only; no nanoparticle formulation is recommended.",
            use_in_decision="Flag carrier-release, adsorption, and toxicity-attribution uncertainty.",
            url_or_ref="seed://formulation/nanoparticle-carrier-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-salt-serum-protease",
            claim="Salt, serum proteins, and protease contexts can alter apparent AMP activity, stability, or availability.",
            formulation_type=FormulationType.SOLUTION,
            limitation="Sequence and formulation context must be reviewed against source-specific assay conditions.",
            use_in_decision="Add salt/serum/protease context as a required evidence-review dimension.",
            url_or_ref="seed://formulation/context-sensitivity-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-polymer-film",
            claim="Polymer film or scaffold contexts require review of matrix binding, release definition, and local exposure interpretation.",
            formulation_type=FormulationType.POLYMER_FILM,
            limitation="General review category only; no polymer or processing condition is recommended.",
            use_in_decision="Use for material-context risk flags and human formulation review questions.",
            url_or_ref="seed://formulation/polymer-film-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-topical-local-tolerance",
            claim="Topical cream or ointment contexts require local tolerance and excipient interaction review before interpreting peptide fit.",
            formulation_type=FormulationType.CREAM,
            limitation="General review category only; no clinical or topical product recommendation is implied.",
            use_in_decision="Flag local tolerance, excipient class, and release/context uncertainty.",
            url_or_ref="seed://formulation/topical-category",
            **base,
        ),
        FormulationEvidenceCard(
            evidence_id="seed-form-excipient-reference",
            claim="Excipient references should be treated as official or manual context metadata, not as AMP compatibility evidence by themselves.",
            source_type=SourceType.OFFICIAL_REFERENCE,
            source_name="FDA Inactive Ingredient Database category",
            source_url="https://www.fda.gov/",
            license="official_reference_terms_apply",
            provenance="AMPilot formulation source registry seed",
            formulation_type=FormulationType.UNKNOWN,
            evidence_level=EvidenceLevel.OFFICIAL_REFERENCE,
            limitation="Official inactive-ingredient context does not establish peptide compatibility or performance.",
            use_in_decision="Use only as source/provenance context for human formulation review.",
            url_or_ref="https://www.fda.gov/",
            assay_context="official reference metadata only; not an executable formulation recommendation",
        ),
    ]
