from __future__ import annotations

import unittest

from amp.data_quality.coverage_matrix import normalize_matrix_formulation_type
from amp.formulation.normalization import normalize_formulation_type
from amp.formulation.query_matrix import FORMULATION_TYPES
from amp.formulation.schemas import FormulationType


class NormalizeFormulationTypeTestCase(unittest.TestCase):
    def test_catheter_text_is_classified_as_catheter_coating_not_generic_coating(self) -> None:
        self.assertEqual(
            normalize_formulation_type("Antimicrobial peptide coating for urinary catheter biofilm prevention"),
            FormulationType.CATHETER_COATING,
        )

    def test_catheter_hydrogel_is_still_bucketed_as_catheter_coating(self) -> None:
        # A catheter use case matters more for coverage than the underlying
        # material -- catheter is checked ahead of hydrogel/coating.
        self.assertEqual(
            normalize_formulation_type("AMP-loaded hydrogel coating on central venous catheter"),
            FormulationType.CATHETER_COATING,
        )

    def test_food_and_agriculture_text_is_classified(self) -> None:
        self.assertEqual(
            normalize_formulation_type("Antimicrobial peptide food packaging film for post-harvest crop preservation"),
            FormulationType.FOOD_AGRICULTURE,
        )

    def test_agricultural_spray_text_is_classified(self) -> None:
        self.assertEqual(
            normalize_formulation_type("Antimicrobial peptide agricultural spray for plant pathogen control"),
            FormulationType.FOOD_AGRICULTURE,
        )

    def test_existing_classifications_are_unchanged(self) -> None:
        cases = {
            "AMP-loaded hydrogel for wound healing": FormulationType.HYDROGEL,
            "Nanoparticle-encapsulated antimicrobial peptide": FormulationType.NANOPARTICLE,
            "Liposomal delivery of antimicrobial peptide": FormulationType.LIPOSOME,
            "Polymer film with embedded antimicrobial peptide": FormulationType.POLYMER_FILM,
            "Antibacterial surface coating on titanium implant": FormulationType.COATING,
            "Wound dressing loaded with antimicrobial peptide": FormulationType.WOUND_DRESSING,
            "Topical cream formulation of antimicrobial peptide": FormulationType.CREAM,
            "Antimicrobial peptide ointment for skin infection": FormulationType.OINTMENT,
            "Oil-in-water emulsion of antimicrobial peptide": FormulationType.EMULSION,
            "Antimicrobial peptide-seeded tissue engineering scaffold": FormulationType.SCAFFOLD,
            "Aqueous buffer solution of antimicrobial peptide": FormulationType.SOLUTION,
            "Antimicrobial peptide mechanism of action review": FormulationType.UNKNOWN,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(normalize_formulation_type(text), expected)

    def test_none_text_is_unknown(self) -> None:
        self.assertEqual(normalize_formulation_type(None), FormulationType.UNKNOWN)


class MatrixFormulationTypeAliasTestCase(unittest.TestCase):
    def test_new_types_round_trip_into_the_coverage_matrix_without_needing_an_alias(self) -> None:
        for member in (FormulationType.CATHETER_COATING, FormulationType.FOOD_AGRICULTURE):
            with self.subTest(member=member):
                self.assertIn(member.value, FORMULATION_TYPES)
                self.assertEqual(normalize_matrix_formulation_type(member.value), member.value)

    def test_material_surface_matrix_row_is_still_a_known_but_unreachable_gap(self) -> None:
        # Documented, intentional limitation: nothing currently classifies a
        # card into material_surface. This test pins that fact so a future
        # change to close the gap updates this test deliberately.
        self.assertIn("material_surface", FORMULATION_TYPES)
        self.assertFalse(hasattr(FormulationType, "MATERIAL_SURFACE"))


if __name__ == "__main__":
    unittest.main()
