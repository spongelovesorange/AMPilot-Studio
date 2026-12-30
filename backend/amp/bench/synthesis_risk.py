"""What the sequence alone already says about making it, before the order goes in.

`synthesis_order.py` beside this file tells a researcher what to enter on a peptide company's
form. Everything it said was generic: the same eight answers for every sequence. But most of
what goes wrong in solid-phase synthesis is readable off the sequence, and the researcher finds
out eight weeks later from a certificate of analysis they cannot interpret.

Each rule here has a published source, a predicate over the one-letter sequence, and a stated
limit on what it may claim. Several things that are textbook knowledge are deliberately ABSENT
-- N-terminal Gln cyclising to pyroglutamate, Met and Trp oxidation during cleavage, Asn/Gln
deamidation -- because this round did not find a primary source for each with a rate attached,
and this repository does not publish a number without one.

What is NOT here and used to be asserted next door: that "what makes a sequence difficult is
largely what makes an antimicrobial peptide work -- stretches of hydrophobic residues aggregate
on the resin". It is a good sentence and it is wrong in both halves. On-resin aggregation
tracks COMPOSITION and not order (shuffling the sequence left aggregation unchanged, 58.0 +/-
3.5 % against 57.7 +/- 3.3 %, and 19 of 20 shuffled aggregating peptides stayed aggregating),
and the residues that promote it are the beta-branched aliphatics and Ser/Thr, while Phe, Tyr
and Arg are among those that reduce it most -- so the cationic, amphipathic character that makes
an AMP work is, if anything, protective. The real sequence-readable liabilities for an AMP are
aspartimide at Asp-X and racemisation at Cys and His.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List

from amp.tools.sequence_utils import molar_extinction_at_280, normalize_sequence

# IUPAC/CIAAW standard atomic weights, the same convention as AVG_ELEMENT_MASS in
# candidate_evidence_dossier; fluorine and chlorine are added because a counter-ion needs them.
_ATOM = {"C": 12.0107, "H": 1.00794, "O": 15.9994, "F": 18.998403163, "Cl": 35.453}


def _formula_mass(atoms: Dict[str, int]) -> float:
    return sum(_ATOM[element] * count for element, count in atoms.items())


# A peptide isolated as a salt weighs the free base PLUS the whole acid, one per protonated
# basic site -- not the anion. Every vendor's own worked example uses the acid mass (a 1000 Da
# peptide with two TFA is quoted as 1228 Da, i.e. 2 x 114), and the difference is the proton
# that moved onto the peptide. Getting this wrong understates the counter-ion load by
# n x 1.008 Da, which is the same class of mistake as the C-terminal amide shift next door.
COUNTERION_MASS_DA = {
    "tfa": _formula_mass({"C": 2, "H": 1, "F": 3, "O": 2}),        # trifluoroacetic acid
    "acetate": _formula_mass({"C": 2, "H": 4, "O": 2}),            # acetic acid
    "hcl": _formula_mass({"H": 1, "Cl": 1}),                       # hydrochloric acid
}
COUNTERION_LABEL = {"tfa": "TFA (trifluoroacetate)", "acetate": "acetate", "hcl": "hydrochloride"}

# Asp-X motifs that cyclise to the aspartimide during repeated piperidine deprotection. The two
# groups are exactly what the source distinguishes and nothing more: Kong et al. single Gly out,
# and name seven other C-terminal neighbours that make Asp "especially Asi-prone".
#
# An earlier draft of this table had four tiers and included Gln, on a report that the only
# support was vendor documentation. Kong does not name Gln, and no verified source for it was
# found, so it is gone -- a motif asserted without a source would put a warning on a researcher's
# order form that nothing stands behind.
ASPARTIMIDE_SINGLED_OUT = ("G",)
ASPARTIMIDE_NAMED = ("A", "S", "T", "C", "R", "D", "N")
ASPARTIMIDE_TIERS = {"singled_out": ASPARTIMIDE_SINGLED_OUT, "named": ASPARTIMIDE_NAMED}
ASPARTIMIDE_REFERENCE = (
    "Kong, van den Braak & Neumann, Aspartimide Formation and Its Prevention in Fmoc Chemistry "
    "Solid Phase Peptide Synthesis, ChemBioChem 26(18):e202500490 (2025), "
    "DOI 10.1002/cbic.202500490: \"The formation is especially prevalent in Asp-Gly motifs, "
    "likely because Gly is the least sterically hindered residue\", and Ala, Ser, Thr, Cys, Arg, "
    "Asp and Asn are named as the other neighbours that make Asp especially Asi-prone")
# Measured mitigations from the same review, on its scorpion toxin II model unless stated.
ASPARTIMIDE_MITIGATIONS = (
    "~50 % morpholine in place of piperidine: 1.2 % aspartimide against 9.2 % at room "
    "temperature, and 4.3 % against over 70 % at 45 C",
    "Hmb backbone protection on the following residue: 90 % yield of the target peptide "
    "against 30 % unmodified",
    "5 % formic acid as an additive: aspartimide down by 90 % (parathyroid hormone synthesis)",
    "Cys protecting group matters where the neighbour is Cys: Asp(OtBu)-Cys(Acm) gave 27 % "
    "against 5.5 % for Asp(OtBu)-Cys(Trt)",
)
# Monoisotopic masses, SEPARATE from the average-weight table above and not interchangeable with
# it. The salt arithmetic above is about what a balance reads, which is an average mass. A peak
# position in a mass spectrum is monoisotopic, and quoting a 4-decimal shift off average weights
# would be wrong by more than the figure's own precision.
_MONOISOTOPIC = {"C": 12.0, "H": 1.0078250319, "N": 14.0030740052, "O": 15.9949146221}


def _monoisotopic_mass(atoms: Dict[str, int]) -> float:
    return sum(_MONOISOTOPIC[element] * count for element, count in atoms.items())


# WHICH by-products the two documents catch, and which they do not. An earlier version of this
# module said none of them were catchable -- "neither the HPLC purity figure nor the mass
# spectrum rules them out: it is isobaric" -- and that was wrong in a way that mattered: it
# replaced an instruction a researcher can act on with a warning they can only worry about.
# Cisse & Aucagne separate the cases. The aspartimide itself has LOST A WATER, so it sits at
# M-18 and a mass spectrum shows it; the piperidides formed when piperidine opens the ring sit
# at M+67. Only the ring-opened aspartyl peptides and their D-epimers are isobaric, and the
# source counts exactly three of those. So the right thing to tell a researcher is what to ask
# the vendor to look FOR, plus an honest statement of the residue that no document will catch.
ASPARTIMIDE_MASS_SHIFT_DA = -_monoisotopic_mass({"H": 2, "O": 1})
PIPERIDIDE_MASS_SHIFT_DA = (_monoisotopic_mass({"C": 5, "H": 11, "N": 1})
                            + ASPARTIMIDE_MASS_SHIFT_DA)
ASPARTIMIDE_DETECTION_REFERENCE = (
    "Cisse & Aucagne, Hmb backbone protection for the prevention of aspartimide formation "
    "during Fmoc solid-phase peptide synthesis, Chem Sci 16(32):14496-14508 (2025), "
    "DOI 10.1039/d5sc03824c: the aspartimide is reported as an \"M-18, loss of a water "
    "molecule\" by-product, isoAsp has \"the same molecular mass as the parent Asp peptide\", "
    "and \"three of the byproducts are isobaric to the target (identical molecular mass)\". In "
    "the authors' earlier SUMO-2 synthesis the M-18 by-product reached about 15 % and "
    "\"could not be separated by HPLC\" -- which is why the purity percentage alone is not the "
    "document to rely on even for the by-product that DOES shift the mass. The ring-opening "
    "products are those of the scheme in Iris Biotech's aspartimide technical note "
    "(D/L-alpha- and D/L-beta-peptides by hydrolysis, D/L-alpha- and D/L-beta-piperidides by "
    "piperidine attack); the two mass shifts are calculated from those formulae here rather "
    "than quoted, and reproduce the +67.0786 Da the vendor literature reports")
# What to ask for, in the order of what a vendor can actually answer.
ASPARTIMIDE_WHAT_THE_DOCUMENTS_CATCH = (
    "Two of the by-products DO shift the mass and are worth naming in the order: the "
    "aspartimide itself at M{aspartimide:+.0f} Da, and the piperidides at "
    "M{piperidide:+.0f} Da. Ask for the LC-MS trace and for a statement on whether either peak "
    "is present -- the purity percentage alone will not tell you, and in one published case the "
    "M-18 by-product reached about 15 % without being separable by HPLC"
).format(aspartimide=ASPARTIMIDE_MASS_SHIFT_DA, piperidide=PIPERIDIDE_MASS_SHIFT_DA)
ASPARTIMIDE_WHAT_NO_DOCUMENT_CATCHES = (
    "What remains invisible is the ring-opened aspartyl peptides: the beta-aspartyl peptide "
    "forms in about a 3:1 ratio against the alpha-aspartyl product, and three of the "
    "by-products are isobaric with the target, so for those the mass is unchanged and they are "
    "reported as difficult to separate chromatographically. A batch can meet 95 % by HPLC and "
    "match its expected mass while carrying them")
# And why it matters for an antimicrobial peptide specifically rather than being a yield loss.
ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE = (
    "Cebrian, Domingo & Reig, Synthesis of peptide sequences related to thrombospondin: factors "
    "affecting aspartimide by-product formation, J Pept Res 62:238-244 (2003), "
    "DOI 10.1046/j.1399-3011.2003.00093.x, report that for their Asp-Gly thrombospondin "
    "fragments \"the aspartimide containing sequence resulted to be more active than the linear "
    "one\" -- so the contamination is not only a yield loss: an assay can return a real result "
    "that belongs to a different molecule")
# The standard Asp-Gly fix and the residue it can damage. Vendor documentation, and relevant
# here because antimicrobial peptides are often tryptophan-rich.
DMB_CONFLICTS_WITH_TRYPTOPHAN = (
    "The Dmb/Hmb backbone protection that suppresses Asp-Gly aspartimide is reported by vendors "
    "to react with tryptophan already in the sequence, so a peptide carrying both needs the "
    "vendor told about both rather than the standard fix applied blind")
RACEMISATION_REFERENCE = (
    "Han et al., J Org Chem 62:4307-4312 (1997) measured 5-33 % D-isomer at Cys under standard "
    "activation with pre-activation; Hibino & Nishiuchi (2014) treat <1.0 % D as the bar. For a "
    "C-terminal Cys the mechanism is different -- the residue is esterified to the resin and "
    "racemises under the repeated 20 % piperidine/DMF of subsequent deprotections, reported on "
    "trityl resin by Hibino, Miki & Nishiuchi -- and the reported remedy is the sulfur "
    "protecting group rather than the linker: Behrendt, White & Offer, Advances in Fmoc "
    "solid-phase peptide synthesis, J Pept Sci 22:4-27 (2016), DOI 10.1002/psc.2836, report "
    "MBom as the most effective of those compared, down to 0.4 % D-Cys, with the reduction "
    "tracking lower steric bulk and higher electron density at sulfur")
CLEAVAGE_REFERENCE = (
    "King, Fields & Fields, Int J Pept Protein Res 36:255-266 (1990), Reagent K: "
    "82.5 % TFA / 5 % phenol / 5 % water / 5 % thioanisole / 2.5 % ethanedithiol")
EXTINCTION_REFERENCE = "Pace et al., Protein Sci 4:2411-2423 (1995)"
NET_CONTENT_REFERENCE = (
    "Sikora et al., Amino Acids 50:609-619 (2018), DOI 10.1007/s00726-017-2536-9, measured "
    "0.60-0.75 mg peptide per mg of lyophilised salt across five cationic AMPs (A214, which the "
    "authors state is relative and not an absolute content); Erckes et al., Pharmaceuticals "
    "18:1163 (2025), DOI 10.3390/ph18081163, measured 0.333 +/- 0.008 mg TFA per mg of peptide "
    "salt by HPLC-ELSD and found synthetic peptides carry TFA in EXCESS of their charge "
    "stoichiometry, so the arithmetic below is an upper bound on the peptide fraction")


def basic_sites(sequence: str, *, n_terminus_free: bool = True) -> int:
    """Protonated sites a counter-ion pairs with at preparative-HPLC pH (~2, 0.1 % TFA).

    Arg, Lys, His and the free N-terminus. His is counted because at pH 2 it is protonated;
    at assay pH most of it is not, which is why this is a statement about what comes out of the
    lyophiliser and not about net charge in a well.
    """
    seq = normalize_sequence(sequence)
    return seq.count("R") + seq.count("K") + seq.count("H") + (1 if n_terminus_free else 0)


def net_peptide_content(sequence: str, free_base_mass_da: float, *, counterion: str = "tfa",
                        n_terminus_free: bool = True) -> Dict[str, Any]:
    """The peptide fraction of what the researcher will weigh, for THIS sequence.

    `synthesis_order` used one constant, 0.6, for every peptide. The quantity is not constant:
    it falls as the peptide gets more cationic, because every basic site brings a counter-ion
    with it. For a 20-mer at MW 2300 with seven basic sites that is 74 % as a TFA salt, 85 % as
    an acetate and 90 % as a hydrochloride -- before any bound water.

    Returned as an upper bound, deliberately. Erckes et al. (2025) measured more TFA than charge
    stoichiometry predicts, and a lyophilised cationic peptide also holds water that this does
    not model, so the true figure is lower. Sizing an order from the upper bound under-orders;
    `synthesis_order` therefore keeps its conservative measured default for the quantity
    arithmetic and uses this to tell the researcher what to ASK for.
    """
    key = str(counterion or "tfa").strip().lower()
    if key not in COUNTERION_MASS_DA:
        raise ValueError(f"unknown counter-ion {counterion!r}; expected one of "
                         f"{sorted(COUNTERION_MASS_DA)}")
    sites = basic_sites(sequence, n_terminus_free=n_terminus_free)
    counterion_da = COUNTERION_MASS_DA[key] * sites
    free_base = float(free_base_mass_da)
    salt = free_base + counterion_da
    return {
        "counterion": key,
        "counterion_label": COUNTERION_LABEL[key],
        "basic_sites": sites,
        "counterion_mass_da": round(counterion_da, 2),
        "salt_mass_da": round(salt, 2),
        "theoretical_peptide_fraction": round(free_base / salt, 4) if salt else 0.0,
        "is_an_upper_bound": True,
        "excludes": "bound water, and any TFA beyond charge stoichiometry",
        "reference": NET_CONTENT_REFERENCE,
    }


def aspartimide_sites(sequence: str) -> List[Dict[str, Any]]:
    """Asp-X positions that will cyclise, with how many deprotection cycles each will sit through.

    No predicted percentage, on purpose. The same motif varied about two-fold with flanking
    sequence (17 % against 32 % in two Asp-Gly hexapeptides) and about five-fold with the
    neighbour's protecting group, and the protecting group is the vendor's choice rather than a
    property of the sequence. What is reportable is the position, the tier of evidence, and the
    exposure -- a motif near the C-terminus sits through every subsequent cycle.
    """
    seq = normalize_sequence(sequence)
    found = []
    for index, residue in enumerate(seq[:-1]):
        if residue != "D":
            continue
        neighbour = seq[index + 1]
        tier = ("singled_out" if neighbour in ASPARTIMIDE_SINGLED_OUT else
                "named" if neighbour in ASPARTIMIDE_NAMED else None)
        if tier is None:
            continue
        found.append({
            "position": index + 1,
            "motif": f"Asp-{neighbour}",
            "tier": tier,
            # The standard fix for this motif is the one that can damage Trp.
            "dmb_fix_conflicts_with_tryptophan": tier == "singled_out" and "W" in seq,
            # Each residue sits through one Fmoc removal per subsequent coupling.
            "deprotection_cycles_after_it": len(seq) - 1 - (index + 1),
            "reference": ASPARTIMIDE_REFERENCE,
        })
    return found


def racemisation_risk(sequence: str) -> Dict[str, Any]:
    """Cys and His racemise during activation; one residue is enough to matter.

    `synthesis_order` keyed everything about cysteine on a count of four, which is the threshold
    for disulfide FOLDING being hard. Racemisation is a different problem with a different
    threshold: it fires at one.
    """
    seq = normalize_sequence(sequence)
    at_risk = {residue: seq.count(residue) for residue in ("C", "H") if seq.count(residue)}
    c_terminal = seq[-1] if seq else ""
    return {
        "residues": at_risk,
        "fires": bool(at_risk),
        # A C-terminal Cys or His is attached to the resin as an ESTER, and that ester
        # racemises under the repeated 20 % piperidine the rest of the synthesis needs -- so the
        # exposure grows with every residue added after it.
        #
        # This used to say "2-chlorotrityl resin is the standard answer", which is wrong and
        # wrong in the expensive direction, because it is the remedy a researcher would have
        # asked the vendor for. The racemisation is REPORTED ON trityl resin: Hibino, Miki &
        # Nishiuchi observed it for C-terminal Cys esterified to Trt resin under repeated
        # 20 % piperidine/DMF. What the literature attributes the improvement to is the SULFUR
        # protecting group, not the linker -- the Behrendt review reports MBom as most effective,
        # down to 0.4 % D-Cys, and correlates the reduction with less steric bulk and more
        # electron density at sulfur. So the key is named for the problem, not for a remedy.
        "c_terminal_residue_racemises_on_the_linker": c_terminal in ("C", "H"),
        "also_racemises": "Asp" if "D" in seq else "",
        # Read from the one table rather than written again here; this was the ninth copy.
        "acceptance_bar": _bar_text("chirality") + ", stated on the certificate of analysis",
        "reference": RACEMISATION_REFERENCE,
    }


def cleavage_cocktail(sequence: str) -> Dict[str, Any]:
    """Which cleavage cocktail the oxidation-prone residues in this sequence require."""
    seq = normalize_sequence(sequence)
    scavenged = {residue: seq.count(residue) for residue in ("M", "W", "C") if seq.count(residue)}
    return {
        "residues": scavenged,
        "fires": bool(scavenged),
        "cocktail": "Reagent K" if scavenged else "",
        "composition": ("82.5 % TFA / 5 % phenol / 5 % water / 5 % thioanisole / "
                        "2.5 % ethanedithiol" if scavenged else ""),
        "reference": CLEAVAGE_REFERENCE if scavenged else "",
    }


def disulfide_isomers(sequence: str) -> Dict[str, Any]:
    """How many distinct disulfide pairings the cysteines in this sequence allow.

    The count, not a route recommendation. Two pairs give three isomers, three give fifteen,
    four give one hundred and five -- (2p-1)!! for p pairs. This is combinatorics rather than a
    literature finding, and it is the number worth showing a researcher instead of the bare
    assertion that four cysteines means recombinant expression.
    """
    seq = normalize_sequence(sequence)
    count = seq.count("C")
    pairs, isomers = count // 2, 1
    for odd in range(2 * pairs - 1, 0, -2):
        isomers *= odd
    return {
        "cysteines": count,
        "pairs": pairs,
        "free_thiol": count % 2 == 1,
        "possible_pairings": isomers if pairs else 0,
        "basis": "combinatorics, (2p-1)!! for p pairs -- not a measured success rate",
    }


def how_to_check_what_arrived(sequence: str) -> Dict[str, Any]:
    """Whether absorbance at 280 nm can confirm the contents of the vial at all.

    Many antimicrobial peptides are Lys/Arg/Leu-rich with no aromatic residue, and for those
    A280 is not merely imprecise, it is unavailable. Magainin-2 and pexiganan both return zero.
    """
    seq = normalize_sequence(sequence)
    epsilon = molar_extinction_at_280(seq)
    return {
        "aromatic_residues": {residue: seq.count(residue)
                              for residue in ("W", "Y") if seq.count(residue)},
        "extinction_coefficient_m1cm1": epsilon,
        "a280_usable": epsilon > 0,
        "reference": EXTINCTION_REFERENCE,
    }


def gross_weight_favours_the_most_cationic(candidates: List[Dict[str, Any]], *,
                                           counterion: str = "tfa") -> Dict[str, Any]:
    """Weighing by gross mass is NOT a common-mode error across a batch of candidates.

    This is the finding that matters most on this page, and it is specific to a tool that
    designs antimicrobial peptides. Every basic site brings a counter-ion, so the peptide
    fraction of the powder falls as the candidate gets more cationic. Weigh two candidates by
    gross mass and the more cationic one is dosed with LESS peptide than the label says,
    relative to the other -- so its MIC reads lower, and it wins the comparison partly on
    counter-ion mass.

    AMP design rewards net charge, and this repository's own models and charge-optimum module do
    exactly that. So the bias points the same way as the prediction: the candidate the model
    liked best is the candidate most over-credited on the plate, and it will not look like an
    artefact. It will look like the model was right.

    `candidates` is a list of {"sequence", "mass_da"} and may carry anything else.
    """
    scored = []
    for entry in candidates or []:
        sequence = str((entry or {}).get("sequence") or "")
        mass = (entry or {}).get("mass_da")
        if not sequence or not mass:
            continue
        content = net_peptide_content(sequence, float(mass), counterion=counterion)
        scored.append({"sequence": sequence,
                       "basic_sites": content["basic_sites"],
                       "theoretical_peptide_fraction": content["theoretical_peptide_fraction"]})
    if len(scored) < 2:
        return {"fires": False, "candidates": scored}
    richest = max(scored, key=lambda row: row["theoretical_peptide_fraction"])
    poorest = min(scored, key=lambda row: row["theoretical_peptide_fraction"])
    ratio = (richest["theoretical_peptide_fraction"] / poorest["theoretical_peptide_fraction"]
             if poorest["theoretical_peptide_fraction"] else 1.0)
    return {
        "fires": ratio >= 1.05,
        "ratio": round(ratio, 4),
        "relative_overdose_percent": round((ratio - 1.0) * 100.0, 1),
        "most_cationic": poorest,
        "least_cationic": richest,
        "candidates": scored,
        "why": ("The most cationic candidate carries the most counter-ion, so gross-weight "
                "dosing puts the least peptide in its wells and reads its MIC lowest."),
        "reference": NET_CONTENT_REFERENCE,
    }


# The absorbance window a reading is trustworthy in. DECLARED, not cited: at high absorbance a
# spectrophotometer's stray light makes the Beer-Lambert line bend, and below about a tenth the
# reading is mostly baseline. 0.1-1.0 is the range instruments are routinely specified over.
# Stated as a convention so a researcher whose instrument differs can substitute their own.
READABLE_A280 = (0.1, 1.0)
# Beer-Lambert path length. A standard cuvette.
PATH_LENGTH_CM = 1.0


# What top concentration published ANTIBACTERIAL assays actually reach, MEASURED from this
# repository's own catalogue rather than assumed. Every right-censored MIC entry is censored
# because its plate stopped before inhibiting growth, so the bound it carries IS that plate's
# top well. Of 1256 right-censored MIC entries, 424 are reported in ug/mL; restricted to the
# bacterial ones -- which is what an antibacterial screen is -- n = 359:
#
#     median 200    p90 512    max 1024      (the 65 fungal entries run higher at the median,
#                                             300, and are deliberately excluded)
#
# These are reported, not enforced. Nothing here refuses a top well; the p90 is used only to
# tell a researcher when a recommendation has gone past what published work actually does,
# which is a real signal that the candidate is weak rather than that the plate is wrong.
MIC_ASSAY_TOP_WELL_MEDIAN_UG_PER_ML = 200.0
MIC_ASSAY_TOP_WELL_P90_UG_PER_ML = 512.0
MIC_ASSAY_TOP_WELL_REFERENCE = (
    "Calculated from this repository's own catalogue: the 359 right-censored bacterial MIC "
    "entries reported in ug/mL, each of which records the concentration its assay stopped at "
    "(median 200, p90 512, max 1024 ug/mL). Not a recommendation from the literature -- a "
    "measurement of what published antibacterial assays actually ran to")


# The five things the order form tells a researcher to demand from the vendor, each with the
# number that decides whether the batch is acceptable. They were written out in prose across
# eight places in two files -- the "< 1.0 % D-isomer" bar alone appeared eight times -- so
# changing one meant finding all of them, and `acceptance_bar` next door was a ninth copy read
# by nothing but a test.
#
# Nothing here is new science. Every bar and every source is already stated somewhere in the
# order form; this is one definition of what was being said in several voices.
ACCEPTANCE_BARS = (
    {"key": "purity",
     "ask_en": "Analytical HPLC purity, with the trace",
     "ask_zh": "分析型 HPLC 纯度，并附图谱",
     "bar_en": ">= 95 %",
     "bar_zh": "≥ 95%",
     "basis_en": "Declared: the routine research grade, an industry convention rather than a "
                 "literature finding. A first GMP batch is normally specified tighter.",
     "basis_zh": "声明值：定量实验的常规研究级，是行业惯例而不是文献结论。首批 GMP 通常订得更紧。",
     "cost_en": "Below this, what the rest of the vial is was never established, and it can be "
                "active or toxic on its own.",
     "cost_zh": "低于这个数，剩下那部分是什么从来没有确定过，而它本身可能有活性或有毒性。"},
    {"key": "chirality",
     "ask_en": "Chiral purity, and no pre-activation during coupling",
     "ask_zh": "手性纯度，并要求偶联时不做预活化",
     "bar_en": "< 1.0 % D-isomer",
     "bar_zh": "D-异构体 < 1.0%",
     "basis_en": "Hibino & Nishiuchi (2014) treat < 1.0 % D as the bar; Han et al., J Org Chem "
                 "62:4307-4312 (1997) measured 5-33 % D at Cys under standard activation with "
                 "pre-activation.",
     "basis_zh": "Hibino & Nishiuchi (2014) 以 D-异构体 < 1.0% 为验收线；Han 等，J Org Chem "
                 "62:4307-4312 (1997) 实测标准活化加预活化时 Cys 位点 D-异构体为 5–33%。",
     "cost_en": "A D-residue is a different molecule with the same mass and the same retention "
                "time, so neither document on the certificate rules it out.",
     "cost_zh": "D-型残基是另一个分子，质量相同、保留时间也相近，CoA 上两份文件都排除不掉它。"},
    {"key": "net_content",
     "ask_en": "MEASURED net peptide content by quantitative amino-acid analysis",
     "ask_zh": "用定量氨基酸分析给出**实测**净肽含量",
     "bar_en": "a measured number, not a nominal one",
     "bar_zh": "要实测值，不要标称值",
     "basis_en": "Sikora et al., Amino Acids 50:609-619 (2018) measured 0.60-0.75 mg peptide "
                 "per mg of lyophilised salt across five cationic AMPs.",
     "basis_zh": "Sikora 等，Amino Acids 50:609-619 (2018) 在五条阳离子 AMP 上实测每毫克冻干盐"
                 "含肽 0.60–0.75 mg。",
     "cost_en": "Weighing by gross mass dilutes the dose by whatever the counter-ion and the "
                "water account for, which reads as a weak peptide rather than as a dilution.",
     "cost_zh": "按毛重称量，剂量会被反离子和水稀释掉一截，而结果读起来像肽弱，不像配低了。"},
    {"key": "counterion",
     "ask_en": "Residual counter-ion QUANTIFIED on the certificate",
     "ask_zh": "CoA 上给出**实测**残留反离子含量",
     "bar_en": "a number, by 19F NMR or HPLC-ELSD",
     "bar_zh": "要一个数，方法用 19F NMR 或 HPLC-ELSD",
     "basis_en": "Erckes et al., Pharmaceuticals 18:1163 (2025): both validated under "
                 "ICH Q2(R2); FT-IR is suitable only for qualitative confirmation.",
     "basis_zh": "Erckes 等，Pharmaceuticals 18:1163 (2025)：两种方法都按 ICH Q2(R2) 验证过；"
                 "FT-IR 只适合定性确认。",
     "cost_en": "Residual TFA has been reported to depress bacterial growth on its own, which "
                "reads as peptide activity.",
     "cost_zh": "已有报道残留 TFA 本身会压低细菌生长，而这会被读成肽的活性。"},
    {"key": "identity",
     "ask_en": "Mass-spectrometry result, with the LC-MS trace",
     "ask_zh": "质谱结果，并附 LC-MS 图谱",
     "bar_en": "matches the expected mass",
     "bar_zh": "与预期质量相符",
     "basis_en": "Calculated neutral average mass for the recorded molecular form and "
                 "terminal modifications; excludes adducts and counter-ions.",
     "basis_zh": "按已记录的分子形式及末端修饰计算中性平均质量，不含加合物与反离子。",
     "cost_en": "Without it an unexpected result cannot be separated into 'the peptide is "
                "inactive' and 'this is not the peptide I designed'.",
     "cost_zh": "没有它，拿到意外结果时分不清是「这条肽没活性」还是「这根本不是我设计的那条」。"},
)


def acceptance_bar_text(key: str, *, chinese: bool = False) -> str:
    """The bar for one acceptance row, in one language, from the single table.

    Public because the order form needs it in six places that each used to write the number
    out by hand. Nine copies of "< 1.0 % D-isomer" existed across two files, which is nine
    places to miss when a bar moves.
    """
    for bar in ACCEPTANCE_BARS:
        if bar["key"] == key:
            return bar["bar_zh"] if chinese else bar["bar_en"]
    raise KeyError(key)


def _bar_text(key: str) -> str:
    return acceptance_bar_text(key)


def acceptance_checklist(sequence: str, free_base_mass_da: float, *,
                         peptide_fraction=None, counterion_label: str = "",
                         purity: float = 0.95) -> List[Dict[str, Any]]:
    """The five acceptance values, filled in with this candidate's own numbers.

    The order form asks a researcher to demand five things and gave them nowhere to write the
    answers down, and no number to check an answer against. This is the printable half of that:
    a bar per row, the source it comes from, and what taking the vendor's default costs.

    It does NOT store anything. A certificate value is a property of a BATCH of powder rather
    than of a candidate -- the same sequence resynthesised is a different lot with a different
    net content -- and the measurements table has no column for a lot. Inventing one to hold
    five numbers would be a schema for a thing nobody has asked to query yet.

    `peptide_fraction` is passed IN rather than recomputed. `net_peptide_content` defaults to a
    TFA counter-ion while every caller on this card uses acetate, so recomputing here would put
    two different percentages for one quantity on one screen.
    """
    rows: List[Dict[str, Any]] = []
    for bar in ACCEPTANCE_BARS:
        row = dict(bar)
        if bar["key"] == "net_content" and peptide_fraction:
            row["this_candidate_en"] = (
                f"theory says at most {peptide_fraction * 100:.0f} %"
                + (f" as the {counterion_label}" if counterion_label else "")
                + f"; the stock volume above assumes that times {purity * 100:.0f} % purity")
            row["this_candidate_zh"] = (
                f"理论上界 {peptide_fraction * 100:.0f}%"
                + (f"（按 {counterion_label}）" if counterion_label else "")
                + f"；上面配母液的体积就是按它乘 {purity * 100:.0f}% 纯度算的")
        if bar["key"] == "identity" and free_base_mass_da:
            row["this_candidate_en"] = f"expected average mass {float(free_base_mass_da):.2f} Da"
            row["this_candidate_zh"] = f"预期平均质量 {float(free_base_mass_da):.2f} Da"
        rows.append(row)
    return rows


def plate_brackets_the_prediction(predicted_mic_um: float, free_base_mass_da: float,
                                  top_ug_per_ml: float) -> Dict[str, Any]:
    """Will this plate reach this candidate's predicted MIC, and if not, what would?

    The pipeline predicts MIC in uM and the order form plans the plate in ug/mL, and nothing
    compared them. A candidate whose MIC sits above the top well returns "> top": a
    right-censored reading, which records only that the answer is somewhere higher. Measured
    across this deployment's own evaluations, 371 of the 1042 candidates that have both a
    predicted MIC and a mass -- 35.6 % -- sit above the 128 ug/mL the order form defaults to,
    and 67.3 % sit above 64 ug/mL, which is one dilution below it.

    The recommendation doubles the researcher's OWN top well rather than snapping to a power of
    two. Real assays do not use a 2^n grid: the commonest censored bounds in the catalogue are
    100, 128, 400, 200, 300, 256, 512 and 500 ug/mL, so a tool that silently rounded to 512
    would be replacing the researcher's series with its own.

    `headroom_dilutions` is COMPUTED from this candidate and this plate. It is deliberately not
    the policy constant below: a figure printed beside a candidate has to be a fact about that
    candidate, and most candidates that clear the bar clear it by more than the minimum.
    """
    from amp.bench.material_and_approval import SERIES_FACTOR
    from amp.bench.translation_risk import micromolar_to_ug_per_ml

    predicted_ug = micromolar_to_ug_per_ml(predicted_mic_um, free_base_mass_da)
    if not predicted_ug or not top_ug_per_ml or top_ug_per_ml <= 0:
        return {}

    # One doubling of headroom is the minimum worth asking for, and it is a DECLARED heuristic
    # rather than a measured threshold. The reasoning: the plate is a two-fold series
    # (SERIES_FACTOR, CLSI M07), so a top well exactly at the predicted MIC puts the answer in
    # the top well itself -- the one well with nothing above it to confirm the trend, and the
    # first to be lost if the prediction is even slightly low.
    wanted = predicted_ug * SERIES_FACTOR
    recommended = float(top_ug_per_ml)
    while recommended < wanted:
        recommended *= SERIES_FACTOR

    headroom = 0
    step = float(predicted_ug)
    while step * SERIES_FACTOR <= top_ug_per_ml:
        headroom += 1
        step *= SERIES_FACTOR

    if top_ug_per_ml < predicted_ug:
        state = "below_prediction"
    elif top_ug_per_ml < wanted:
        state = "no_headroom"
    else:
        state = "bracketed"

    return {
        "predicted_mic_um": round(float(predicted_mic_um), 2),
        "predicted_mic_ug_per_ml": round(predicted_ug, 1),
        "top_well_ug_per_ml": round(float(top_ug_per_ml), 1),
        "state": state,
        "headroom_dilutions": headroom,
        "recommended_top_ug_per_ml": round(recommended, 1),
        "recommendation_changes_the_plate": recommended > float(top_ug_per_ml),
        # Reported, never enforced: past this the candidate is weak by the standard of
        # published work, which is worth knowing before the plate rather than after.
        "above_what_assays_reach": recommended > MIC_ASSAY_TOP_WELL_P90_UG_PER_ML,
        "assays_reach_p90_ug_per_ml": MIC_ASSAY_TOP_WELL_P90_UG_PER_ML,
        "reference": MIC_ASSAY_TOP_WELL_REFERENCE + ("; the one doubling of headroom is "
                     "DECLARED, not measured -- the plate is a two-fold series (CLSI M07), so a "
                     "top well at the predicted MIC leaves the answer in the top well itself"),
    }


def how_to_confirm_the_stock(sequence: str, free_base_mass_da: float,
                             stock_ug_per_ml: float) -> Dict[str, Any]:
    """The expected A280 of the stock just made, and the dilution that makes it readable.

    `how_to_check_what_arrived` answers WHETHER absorbance can confirm this peptide at all. It
    was named as though it answered HOW, and returned an extinction coefficient and a boolean:
    the panel printed "A280  e 5500" and a researcher still had no reading to compare against.
    An epsilon is not a check; A = ecl is.

    This matters most for the peptide that cannot be checked. A Lys/Arg/Leu-rich antimicrobial
    peptide with no Trp or Tyr returns zero, and then there is no absorbance method at all --
    the concentration of that stock is only as good as the balance and the vendor's stated net
    content, which is exactly the figure the order form says not to take on trust. Saying so is
    the point: it is the difference between a number that was verified and one that was assumed.
    """
    check = how_to_check_what_arrived(sequence)
    epsilon = check["extinction_coefficient_m1cm1"]
    out: Dict[str, Any] = {
        "a280_usable": check["a280_usable"],
        "extinction_coefficient_m1cm1": epsilon,
        "aromatic_residues": check["aromatic_residues"],
        "path_length_cm": PATH_LENGTH_CM,
        "readable_window": list(READABLE_A280),
    }
    if not check["a280_usable"]:
        # No aromatic residue. Not a precision problem -- there is no method.
        out["instead"] = (
            "No tryptophan or tyrosine, so absorbance at 280 nm cannot confirm this stock at "
            "any dilution. The concentration then rests on the balance and on the vendor's "
            "stated net peptide content -- the one figure the order form says not to take on "
            "trust -- so this is the candidate to request quantitative amino-acid analysis for")
        out["instead_zh"] = (
            "没有色氨酸或酪氨酸，所以 280 nm 吸光在任何稀释下都确认不了这管母液。"
            "那么浓度就只能靠天平和厂家声称的净肽含量——而后者正是订购表叫你不要轻信的那一个数——"
            "所以这条候选要专门要求做定量氨基酸分析")
        return out

    from amp.bench.translation_risk import ug_per_ml_to_micromolar

    stock_um = ug_per_ml_to_micromolar(stock_ug_per_ml, free_base_mass_da) or 0.0
    molar = stock_um / 1_000_000.0
    neat = epsilon * molar * PATH_LENGTH_CM
    # The round dilution landing NEAREST THE MIDDLE of the window, not merely inside it. The
    # smallest dilution that fits puts the reading on the edge -- for a 1.99 neat absorbance a
    # 2x dilution reads 0.99, and one pipetting slip is outside. The middle is taken
    # geometrically because the window spans a decade. A researcher dilutes by 2, 5, 10, 20,
    # not by 7.3, so the choice is over round factors.
    target = (READABLE_A280[0] * READABLE_A280[1]) ** 0.5
    dilution = min((1, 2, 5, 10, 20, 50, 100, 200, 500, 1000),
                   key=lambda factor: abs(math.log(max(neat / factor, 1e-12)) - math.log(target)))
    out.update({
        "stock_um": round(stock_um, 1),
        "expected_a280_neat": round(neat, 3),
        "dilution": dilution,
        "expected_a280_diluted": round(neat / dilution, 3),
        "readable_neat": neat <= READABLE_A280[1],
        "below_window_even_neat": neat < READABLE_A280[0],
        "reference": (EXTINCTION_REFERENCE + "; the reading is Beer-Lambert A = e c l at a "
                      "1 cm path. Declared, not cited: 0.1-1.0 is taken as the window a "
                      "reading is trustworthy in, because stray light bends the line at high "
                      "absorbance and baseline dominates at low -- substitute your own "
                      "instrument's specified range if it differs"),
    })
    return out


def how_to_make_the_stock(sequence: str, free_base_mass_da: float, gross_mg: float,
                          top_ug_per_ml: float, *, counterion: str = "acetate",
                          purity: float = 0.95, stock_fold: float = 10.0) -> Dict[str, Any]:
    """What to do with the vial once it arrives, in the units the plate is planned in.

    The order form stopped at the order. Between the vial and the plate sits arithmetic that
    nothing in this repository did for the researcher, and the two numbers it needs are the two
    this module already computes and previously only DISPLAYED: the peptide fraction of the
    powder and the molecular weight. A researcher who weighs the gross figure and dissolves it
    to the nominal concentration is dosing low by the counter-ion and the purity together --
    about 25 % for an acetate salt at 95 % -- which reads as a weak peptide.

    It also converts the plate into uM, because this pipeline's own MIC models are trained and
    reported in uM (`mic_uM`) while an order form and a haemolysis assay are in ug/mL. Nothing
    bridged the two, so a researcher could read a predicted MIC of 200 uM, plan a plate to the
    default 128 ug/mL top well, and not see that for a 2.5 kDa peptide the plate stops at about
    51 uM -- a quarter of the predicted MIC. The result then comes back as "> 128 ug/mL": a
    right-censored row, which is exactly the kind of record that made 513 of this repository's
    own haemolysis measurements unusable as training labels.

    Weighing the whole vial is deliberate rather than an aside. Vendors ship these at a few
    milligrams and a cationic peptide is hygroscopic and sticks to spatulas; splitting the vial
    on a balance is where the stated content stops describing what is in the tube.
    """
    # One definition of this conversion, in the module that already owned the other direction.
    from amp.bench.translation_risk import ug_per_ml_to_micromolar

    fraction = net_peptide_content(sequence, free_base_mass_da,
                                   counterion=counterion)["theoretical_peptide_fraction"]
    peptide_mg = float(gross_mg) * fraction * float(purity)
    stock_ug_per_ml = float(top_ug_per_ml) * float(stock_fold)
    volume_ml = peptide_mg / (stock_ug_per_ml / 1000.0) if stock_ug_per_ml else 0.0
    return {
        "weigh": "the whole vial",
        "gross_mg": round(float(gross_mg), 2),
        "peptide_fraction": fraction,
        "purity": float(purity),
        "peptide_mg": round(peptide_mg, 3),
        "stock_fold": float(stock_fold),
        "stock_ug_per_ml": round(stock_ug_per_ml, 1),
        "stock_um": round(ug_per_ml_to_micromolar(stock_ug_per_ml, free_base_mass_da) or 0.0, 1),
        "vehicle_ml": round(volume_ml, 3),
        "vehicle_ul": round(volume_ml * 1000.0, 1),
        # Weigh, dissolve, CONFIRM, plate. The confirmation step was the one with a function
        # named after it and no arithmetic in it.
        "confirm": how_to_confirm_the_stock(sequence, free_base_mass_da, stock_ug_per_ml),
        "top_well_ug_per_ml": round(float(top_ug_per_ml), 1),
        "top_well_um": round(ug_per_ml_to_micromolar(top_ug_per_ml, free_base_mass_da) or 0.0, 1),
        # Not restated here: the diluent and the labware are a decided assay condition already,
        # with their own measurement and citation. Two copies of a rule is how they diverge.
        "diluent_is_an_assay_condition": "labware",
        "reference": (
            "Calculated: gross weight x this sequence's own peptide fraction x purity gives the "
            "peptide actually in the vial, and the free-base mass converts the plate to uM. The "
            "peptide fraction carries its own sources (" + NET_CONTENT_REFERENCE + "). The "
            "diluent and vessel are not restated here because they are a decided assay "
            "condition with their own measured cost -- see the labware row, which is where the "
            "90 % adsorption figure and its citation live"),
    }
