"""The synthesis order form gave every peptide the same eight answers.

Most of what goes wrong in solid-phase synthesis is readable off the sequence before the order
is placed, and the researcher otherwise learns it eight weeks later from a certificate of
analysis. These tests hold the rules to their sources and, more importantly, hold the module to
claiming only what its sources support.
"""
from __future__ import annotations

import pytest

from amp.bench.synthesis_risk import (ASPARTIMIDE_TIERS, COUNTERION_MASS_DA, aspartimide_sites,
                                      basic_sites, cleavage_cocktail, disulfide_isomers,
                                      gross_weight_favours_the_most_cationic,
                                      how_to_check_what_arrived, net_peptide_content,
                                      racemisation_risk)
from amp.tools.sequence_utils import calculate_sequence_metrics, molar_extinction_at_280

PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"
MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"


def mass(sequence):
    return float(calculate_sequence_metrics(sequence)["molecular_weight"])


def test_a_salt_weighs_the_acid_and_not_the_anion():
    """The counter-ion mass is the whole acid, because the proton moved onto the peptide.

    Trifluoroacetic acid is 114.02 Da and trifluoroacetate is 113.02, and every vendor's own
    worked example uses the acid -- a 1000 Da peptide with two TFA quoted as 1228 Da. Taking the
    anion instead understates the counter-ion load by one proton per basic site, which is the
    same class of error as the C-terminal amide shift in candidate_evidence_dossier.
    """
    assert COUNTERION_MASS_DA["tfa"] == pytest.approx(114.023, abs=5e-3)
    assert COUNTERION_MASS_DA["acetate"] == pytest.approx(60.052, abs=5e-3)
    assert COUNTERION_MASS_DA["hcl"] == pytest.approx(36.461, abs=5e-3)
    # The vendor example, reproduced: 1000 Da, two basic sites, TFA salt -> 81 %.
    assert round(1000.0 / (1000.0 + 2 * COUNTERION_MASS_DA["tfa"]), 2) == 0.81


def test_the_peptide_fraction_falls_as_the_candidate_gets_more_cationic():
    """Not one constant. This is the quantity synthesis_order used to hard-code at 0.6."""
    sites = basic_sites(PEXIGANAN)
    assert sites == 10, "ten basic sites: nine Lys plus the free N-terminus"
    tfa = net_peptide_content(PEXIGANAN, mass(PEXIGANAN), counterion="tfa")
    acetate = net_peptide_content(PEXIGANAN, mass(PEXIGANAN), counterion="acetate")
    hcl = net_peptide_content(PEXIGANAN, mass(PEXIGANAN), counterion="hcl")
    assert tfa["theoretical_peptide_fraction"] < acetate["theoretical_peptide_fraction"] \
        < hcl["theoretical_peptide_fraction"]
    # And it is published as an upper bound, because measured TFA exceeds charge stoichiometry.
    assert tfa["is_an_upper_bound"] is True
    assert "bound water" in tfa["excludes"]
    assert "Erckes" in tfa["reference"] and "Sikora" in tfa["reference"]


def test_gross_weight_favours_the_candidate_the_model_already_favours():
    """The finding this module exists for, and the one that is specific to an AMP tool.

    Counter-ion mass is not a common-mode error across a batch: it scales with basic sites, so
    the most cationic candidate is dosed with the least peptide and its MIC reads lowest. AMP
    design rewards net charge and this repository's models do too, so the bias points the same
    way as the prediction and looks like a confirmation rather than an artefact.
    """
    batch = [{"sequence": s, "mass_da": mass(s)} for s in (PEXIGANAN, MELITTIN)]
    found = gross_weight_favours_the_most_cationic(batch)
    assert found["fires"] is True
    assert found["relative_overdose_percent"] > 10
    assert found["most_cationic"]["sequence"] == PEXIGANAN
    assert found["least_cationic"]["sequence"] == MELITTIN
    # One candidate cannot be biased relative to anything.
    assert gross_weight_favours_the_most_cationic(batch[:1])["fires"] is False


def test_aspartimide_fires_on_the_motif_and_refuses_to_predict_a_rate():
    """Asp-Gly is the tier with two measured rates; the module must not turn them into a number.

    The same motif varied about two-fold with flanking sequence and about five-fold with the
    neighbour's protecting group, and the protecting group is the vendor's choice rather than a
    property of the sequence. So position, tier and exposure are reportable and a percentage is
    not.
    """
    sites = aspartimide_sites("GIGKFLDGAKKFGKAFVKILKK")
    assert len(sites) == 1
    found = sites[0]
    assert found["motif"] == "Asp-G" and found["tier"] == "singled_out"
    assert found["deprotection_cycles_after_it"] == 14
    assert "Kong" in found["reference"]
    for key, value in found.items():
        assert "%" not in str(value) or key == "reference", (
            f"{key} states a percentage; a predicted aspartimide rate is not supported")
    # A terminal Asp has no following backbone amide to cyclise onto.
    assert aspartimide_sites("GIGKFLKKAKKFGKAFVKILKD") == []
    # The groups are what the source distinguishes and nothing more. Gln was in an earlier draft
    # on a report that only vendor documentation supported it; Kong et al. do not name it, so a
    # warning for Asp-Gln would have stood on nothing.
    assert set(ASPARTIMIDE_TIERS) == {"singled_out", "named"}
    assert "Q" not in ASPARTIMIDE_TIERS["named"]
    assert aspartimide_sites("GIGKFLDQAKKFGKAFVKILKK") == []
    assert {s["motif"] for s in aspartimide_sites("ADADSDTDCDRDNDA")} == {
        "Asp-A", "Asp-S", "Asp-T", "Asp-C", "Asp-R", "Asp-N"}


def test_racemisation_fires_at_one_cysteine_not_at_four():
    """A count of four is the threshold for disulfide folding, a different problem."""
    assert racemisation_risk("GIGKFLKKACKFGKAFVKILKK")["fires"] is True
    assert racemisation_risk(PEXIGANAN)["fires"] is False
    # A C-terminal Cys or His racemises on attachment, before a chain exists.
    assert racemisation_risk("GIGKFLKKAKKFGKAFVKILKC")[
        "c_terminal_residue_racemises_on_the_linker"] is True
    assert racemisation_risk(PEXIGANAN)["c_terminal_residue_racemises_on_the_linker"] is False
    assert "1.0 %" in racemisation_risk("ACDH")["acceptance_bar"]


def test_the_cleavage_cocktail_is_named_with_its_composition():
    found = cleavage_cocktail(MELITTIN)
    assert found["fires"] and found["cocktail"] == "Reagent K"
    assert "thioanisole" in found["composition"] and "82.5 % TFA" in found["composition"]
    assert "King" in found["reference"]
    assert cleavage_cocktail("GIKKAKKGKAFVKILKK")["fires"] is False


def test_the_disulfide_count_is_the_isomer_count_and_says_it_is_arithmetic():
    assert disulfide_isomers("C" * 4)["possible_pairings"] == 3
    assert disulfide_isomers("C" * 6)["possible_pairings"] == 15
    assert disulfide_isomers("C" * 8)["possible_pairings"] == 105
    assert disulfide_isomers("C" * 3)["free_thiol"] is True
    assert disulfide_isomers(PEXIGANAN)["possible_pairings"] == 0
    assert "not a measured success rate" in disulfide_isomers("CC")["basis"]


def test_a280_is_unavailable_for_an_aliphatic_cationic_peptide():
    """Pexiganan and magainin-2 both return zero, which is the point.

    A researcher planning to check the vial by absorbance needs to know before buying
    spectrophotometer time, and many antimicrobial peptides have no aromatic residue at all.
    """
    assert how_to_check_what_arrived(PEXIGANAN)["a280_usable"] is False
    assert how_to_check_what_arrived("GIGKFLHSAKKFGKAFVGEIMNS")["a280_usable"] is False
    melittin = how_to_check_what_arrived(MELITTIN)
    assert melittin["a280_usable"] is True
    assert melittin["extinction_coefficient_m1cm1"] == 5500


def test_the_extinction_coefficient_has_one_definition():
    """It was written four times inside a single expression before it had a function."""
    import pathlib

    dossier = (pathlib.Path(__file__).resolve().parents[2]
               / "backend/amp/analysis/candidate_evidence_dossier.py").read_text(encoding="utf-8")
    assert "5500" not in dossier and "1490" not in dossier, (
        "the Pace coefficients are back in the dossier; import molar_extinction_at_280 instead")
    assert molar_extinction_at_280("W") == 5500
    assert molar_extinction_at_280("Y") == 1490
    assert molar_extinction_at_280("CC", cystine_pairs=1) == 125


def test_an_unknown_counterion_is_refused_rather_than_defaulted():
    """Silently treating an unrecognised salt as TFA would misreport the mass it is not."""
    with pytest.raises(ValueError, match="unknown counter-ion"):
        net_peptide_content(PEXIGANAN, mass(PEXIGANAN), counterion="sulfate")


def test_the_standard_asp_gly_fix_is_flagged_when_it_can_damage_a_tryptophan():
    """Dmb/Hmb backbone protection suppresses Asp-Gly aspartimide and is reported to react with
    tryptophan already in the sequence. Antimicrobial peptides are frequently Trp-rich, so the
    standard fix and the molecule can be in conflict -- and a vendor applying it blind would
    damage the peptide while solving the problem it was asked about."""
    with_trp = aspartimide_sites("GIGKWLDGAKKFGKAFVKILKK")
    assert with_trp[0]["dmb_fix_conflicts_with_tryptophan"] is True
    assert aspartimide_sites("GIGKFLDGAKKFGKAFVKILKK")[0][
        "dmb_fix_conflicts_with_tryptophan"] is False
    # Only the motif the Dmb fix is for. Asp-Arg is not treated with a Gly dipeptide.
    assert aspartimide_sites("GIGKWLDRAKKFGKAFVKILKK")[0][
        "dmb_fix_conflicts_with_tryptophan"] is False


def test_the_aspartimide_byproduct_is_isobaric_so_the_certificate_cannot_rule_it_out():
    """The order form asks for a mass spectrum and an HPLC trace and says they separate "this
    peptide is inactive" from "this is not the peptide I designed". For an Asp-containing
    sequence they only partly do -- and this module said, for a while, that they did not do it
    at all: "neither the HPLC purity figure nor the mass spectrum rules them out: it is
    isobaric". That was wrong, and wrong in the direction that costs a researcher something,
    because it replaced an instruction they can act on with a warning they can only worry about.

    Two of the by-products shift the mass. The aspartimide has lost a water, so it sits at M-18;
    the piperidides formed when piperidine opens the ring sit at M+67. Those are peaks a vendor
    can be asked to look for. Only the ring-opened aspartyl peptides and their D-epimers are
    isobaric -- three of them -- and those are the ones no document catches.

    So this test pins the SPLIT, not a mood: the text must name what the documents catch as well
    as what they miss, and the two shifts must be CALCULATED from the formulae rather than typed
    in, reproducing the +67.0786 Da the vendor literature reports.

    And it is not only a yield loss, which is why this belongs on an AMP tool's order form: for
    Asp-Gly thrombospondin fragments the aspartimide-containing sequence was reported to be MORE
    active than the linear one, so an assay can return a real number belonging to the by-product.
    """
    from amp.bench.synthesis_risk import (ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE,
                                          ASPARTIMIDE_DETECTION_REFERENCE,
                                          ASPARTIMIDE_MASS_SHIFT_DA,
                                          ASPARTIMIDE_WHAT_NO_DOCUMENT_CATCHES,
                                          ASPARTIMIDE_WHAT_THE_DOCUMENTS_CATCH,
                                          PIPERIDIDE_MASS_SHIFT_DA)

    # Calculated, not asserted: loss of water, and piperidine added across the opened ring.
    assert ASPARTIMIDE_MASS_SHIFT_DA == pytest.approx(-18.0106, abs=1e-4)
    assert PIPERIDIDE_MASS_SHIFT_DA == pytest.approx(67.0786, abs=1e-4)

    # The actionable half: name the peaks and say which document shows them.
    assert "M-18" in ASPARTIMIDE_WHAT_THE_DOCUMENTS_CATCH
    assert "M+67" in ASPARTIMIDE_WHAT_THE_DOCUMENTS_CATCH
    assert "LC-MS" in ASPARTIMIDE_WHAT_THE_DOCUMENTS_CATCH

    # The honest half, kept separate so neither can be read as covering the other.
    assert "isobaric" in ASPARTIMIDE_WHAT_NO_DOCUMENT_CATCHES
    assert "alpha-aspartyl" in ASPARTIMIDE_WHAT_NO_DOCUMENT_CATCHES

    # The claim that there are three isobaric by-products is the source's count, not ours.
    assert "10.1039/d5sc03824c" in ASPARTIMIDE_DETECTION_REFERENCE
    assert "three of the byproducts are isobaric" in ASPARTIMIDE_DETECTION_REFERENCE

    assert "more active than the linear" in ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE
    assert "10.1046/j.1399-3011.2003.00093.x" in ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE


def test_the_order_carries_where_each_liability_sits_not_just_that_it_exists():
    """The chemical route had no drawing of its own.

    Someone who picks recombinant expression has always seen a plasmid map with the fusion
    partner and the cleavage site in the positions they occupy. Someone who picks chemical
    synthesis got the same paragraphs whatever they designed and had to find "Asp-Gly at
    position 17" inside a sentence. A peptide is short enough to draw residue by residue, so
    the order now carries the position of every liability and the interface marks the residue.
    """
    from amp.bench.synthesis_order import sequence_annotations, synthesis_order

    annotated = sequence_annotations(["GIGKWLDGAKKFGKAFVKILKK", "MGKIIKQIKKVYC"])
    assert len(annotated) == 2
    first = annotated[0]
    assert first["length"] == 22 and first["basic_sites"] == 8
    assert 0.0 < first["theoretical_peptide_fraction"] <= 1.0
    assert first["peptide_fraction_is_an_upper_bound"] is True
    kinds = {(m["position"], m["kind"]) for m in first["markers"]}
    assert (7, "aspartimide") in kinds, "the Asp-Gly is at position 7 and has to be marked there"
    assert (5, "oxidation") in kinds, "the tryptophan is at position 5"
    # The Dmb fix for that Asp-Gly reacts with the tryptophan this same peptide carries.
    assert any(m["conflicts_with_tryptophan"] for m in first["markers"] if m["kind"] == "aspartimide")
    # A C-terminal cysteine racemises on attachment, and it is the last residue here.
    second = {(m["position"], m["kind"]) for m in annotated[1]["markers"]}
    assert (13, "racemisation") in second
    # Markers are ordered by position, because the interface draws them along the chain.
    positions = [m["position"] for m in first["markers"]]
    assert positions == sorted(positions)


def test_a_clean_sequence_says_so_rather_than_showing_an_empty_panel():
    from amp.bench.synthesis_order import sequence_annotations

    clean = sequence_annotations(["NAKEIGEGLSSVGKIIGALGKK"])[0]
    assert clean["markers"] == []
    assert clean["a280_usable"] is False, "no Trp or Tyr, so absorbance cannot check the vial"


def test_only_the_chemical_route_carries_the_design_panel():
    """A recombinant run is not placing this order, and drawing it one would be noise."""
    from studio.milestones import production_route
    from amp.bench.synthesis_order import synthesis_order

    chemical = production_route(synthesis_order(length=22, cysteines=0,
                                                sequences=["GIGKWLDGAKKFGKAFVKILKK"]).as_dict())
    assert chemical["route"] == "chemical_synthesis"
    assert chemical["synthesis_design"]["candidates"], "the chemical route needs its drawing"
    assert chemical["synthesis_design"]["fields"], "and the order form beside it"

    recombinant = production_route(synthesis_order(length=150, cysteines=0,
                                                   sequences=["GIGKWLDGAKKFGKAFVKILKK"]).as_dict())
    assert recombinant["route"] == "recombinant_expression"
    assert "synthesis_design" not in recombinant


def test_a_single_cysteine_is_named_as_a_free_thiol_not_as_zero_pairings():
    """One cysteine has no partner, so the pairing count is zero -- and zero reads as "nothing
    here". A free thiol is its own liability: it oxidises and dimerises, and the certificate
    should carry a free-thiol determination. Found by looking at the rendered panel, where a
    peptide with one cysteine showed "Disulfide pairings 0".
    """
    from amp.bench.synthesis_order import sequence_annotations

    one = sequence_annotations(["GKWPFILKCVKKLLKTLKK"])[0]
    assert one["cysteines"] == 1
    assert one["possible_disulfide_pairings"] == 0
    assert one["free_thiol"] is True, "the interface needs this to say more than 0"

    pair = sequence_annotations(["AACCAA"])[0]
    assert pair["cysteines"] == 2 and pair["free_thiol"] is False
    assert pair["possible_disulfide_pairings"] == 1

    none = sequence_annotations(["AAKKAA"])[0]
    assert none["cysteines"] == 0 and none["free_thiol"] is False
