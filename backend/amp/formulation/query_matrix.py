from __future__ import annotations

from typing import Dict, List


FORMULATION_TYPES: list[str] = [
    "hydrogel",
    "wound_dressing",
    "surface_coating",
    "polymer_film",
    "nanoparticle",
    "liposome",
    "solution",
    "emulsion",
    "cream",
    "ointment",
    "scaffold",
    "material_surface",
    "catheter_coating",
    "food_agriculture",
    "unknown",
]

FORMULATION_CONCERNS: list[str] = [
    "solubility",
    "aggregation",
    "salt_context",
    "serum_context",
    "protease_context",
    "pH_context",
    "release_profile",
    "surface_adsorption",
    "matrix_binding",
    "carrier_compatibility",
    "toxicity_context",
    "hemolysis_context",
    "cytotoxicity_context",
    "stability_context",
    "bioavailability_or_local_exposure",
]

FORMULATION_QUERY_MATRIX: Dict[str, List[str]] = {
    "hydrogel": [
        "antimicrobial peptide hydrogel formulation release stability",
        "cationic antimicrobial peptide hydrogel matrix interaction",
        "AMP wound hydrogel delivery antimicrobial peptide",
    ],
    "wound_dressing": [
        "antimicrobial peptide wound dressing formulation",
        "AMP wound dressing hydrogel release cytotoxicity",
        "antimicrobial peptide topical wound delivery stability",
    ],
    "surface_coating": [
        "antimicrobial peptide surface coating material adsorption",
        "AMP coating catheter material surface antimicrobial",
        "peptide immobilization antimicrobial coating activity",
    ],
    "nanoparticle": [
        "antimicrobial peptide nanoparticle delivery stability toxicity",
        "cationic antimicrobial peptide nanoparticle formulation",
        "AMP nanocarrier release antimicrobial peptide",
    ],
    "liposome": [
        "antimicrobial peptide liposome formulation hemolysis",
        "AMP liposomal delivery stability release",
        "cationic peptide liposome interaction antimicrobial",
    ],
    "stability_context": [
        "antimicrobial peptide salt serum protease stability formulation",
        "peptide formulation aggregation solubility antimicrobial",
    ],
}
