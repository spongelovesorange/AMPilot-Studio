"""What the sequence and the arithmetic say about getting a peptide into a body.

Three of the field's eleven development steps are not in this software: real in-vitro
activity, real stability, and anything in vivo. Nothing here changes that. What it does is
the part that IS arithmetic or a sequence count, so the two questions that decide whether
animal work is worth starting stop being answered by intuition:

  Can the required exposure be reached at all in the product form they have in mind?
  Which of the documented in-vivo failure modes does this sequence already carry?

Neither is a prediction of what will happen. The dose arithmetic is a division; the
liabilities are counts and thresholds with the published reason each one matters attached.
The reviews are unanimous that pharmacokinetics is the bottleneck for this class and that
in-vitro potency does not transfer, so a number claiming to predict in-vivo outcome would
be the dishonest thing to build here.
"""
from __future__ import annotations

import re

# Concentration in a topical product, stated as it is on a label. 1 % w/w is 10 mg/g,
# which is 10,000 ug/g, and for an aqueous vehicle ug/g and ug/mL are read as the same.
MICROGRAM_PER_GRAM_PER_PERCENT = 10_000.0

# The only topical antimicrobial peptide to reach phase 3: pexiganan cream at 0.8 %, twice
# daily for 14 days. Its MIC50 and MIC90 against Staphylococcus aureus are both 16 ug/mL,
# so the product carried roughly 500x the MIC and still did not separate from vehicle plus
# standardised wound care. It is the anchor because it settles what this arithmetic can and
# cannot tell you: it says whether the exposure is reachable, never whether it will work.
TOPICAL_ANCHORS = (
    {"product": "pexiganan cream (Locilex)", "loading_percent": 0.8,
     "reference_mic_ug_per_ml": 16.0, "reached_phase": 3, "outcome": "no superiority over vehicle plus standardised wound care",
     "note": "the potency was never the limiting factor"},
)

# A peptide below this mass leaves the circulation through the kidney in minutes rather than
# hours, which is the documented reason systemic AMP exposure is hard to sustain.
# The route the researcher named, read from their own words and never from the model's. A
# systemic request evaluated as a topical one gets loading percentages for a cream and a
# comparison against pexiganan, and never gets the sentence saying this route needs
# pharmacokinetics the software does not have. Narrow on purpose: 外用 and 局部 are the
# ordinary words for the other route and must not match.
_SYSTEMIC_IN_THEIR_WORDS = re.compile(
    r"静脉|注射|血流感染|菌血症|败血症|全身(?:给药|用药|性感染)?|"
    r"intravenous|\bi\.?v\.?\b|systemic|bloodstream|bacter(?:a)?emia|sepsis|injection",
    re.IGNORECASE)

# The anchor for that route, and it is a negative one. Omiganan is a 12-residue indolicidin
# analogue that reached the clinic topically and could not be taken systemically because of
# haemolysis -- the same endpoint this selectivity ratio estimates. Pexiganan, iseganan and
# omiganan all failed phase 3, and a narrow therapeutic window is named among the shared
# reasons. It is here so that a selectivity line set for ordering a batch is not read as a
# safety margin for injecting one.
SYSTEMIC_ANCHOR = {
    "peptide": "omiganan",
    "length_aa": 12,
    "what_happened": "reached the clinic as a topical agent and was not taken systemically, "
                     "because of haemolysis",
    "note_zh": ("全身给药下，溶血就是把真实候选挡在体外的那个终点：omiganan 是 12 残基的 "
                "indolicidin 类似物，外用进了临床，却因为溶血没能走全身。pexiganan、iseganan 和 "
                "omiganan 都止步三期，治疗窗太窄是公认的共同原因之一。这里的选择性比值两边都是"
                "模型估计，它是批内排序用的线，不是可以据以注射的安全边界。"),
    "note_en": ("On a systemic route haemolysis is the endpoint that kept real candidates out of "
                "the body: omiganan, a 12-residue indolicidin analogue, reached the clinic "
                "topically and was not taken systemically because of haemolysis. Pexiganan, "
                "iseganan and omiganan all failed phase 3 and a narrow therapeutic window is "
                "named among the shared reasons. Both sides of this selectivity ratio are model "
                "estimates: it is a line for ordering a batch, not a margin for injecting one."),
}


def administration_route_in_their_words(text):
    """systemic when they said so, otherwise None. Never inferred from the model's prose."""
    return "systemic" if _SYSTEMIC_IN_THEIR_WORDS.search(str(text or "")) else None


RENAL_THRESHOLD_DA = 5000.0
# Above this the index is treated as a binding liability rather than a neutral number: a peptide
# bound to serum albumin is not available to the target.
#
# This was 2.0, chosen for a composition blend that has since been replaced by Boman's published
# index, so the threshold is now the one the source itself draws. Measured on the 1040 real
# candidate sequences in this deployment, the flag moves from 5.9 % to 24.3 % -- a fourfold
# increase, and the expected direction: arginine sits at the extreme of this scale, so cationic
# antimicrobial peptides genuinely score high on the very axis Boman used to separate
# protein-binding peptides from membrane-acting ones.
BOMAN_BINDING_WATCH = 2.48
# A selectivity window this narrow leaves no room between the therapeutic multiple and lysis.
SELECTIVITY_WATCH = 10.0


def micromolar_to_ug_per_ml(micromolar, mass_da):
    if not isinstance(micromolar, (int, float)) or not isinstance(mass_da, (int, float)):
        return None
    if micromolar <= 0 or mass_da <= 0:
        return None
    return micromolar * mass_da / 1000.0


def ug_per_ml_to_micromolar(ug_per_ml, mass_da):
    """The inverse, kept HERE so there is one definition of this conversion.

    The synthesis side needs this direction: this pipeline's MIC models are trained and reported
    in uM (`mic_uM`), while an order form, a haemolysis plate and a certificate of analysis are
    all in ug/mL. Nothing bridged the two, so a researcher could read a predicted MIC of 200 uM,
    plan a plate to a 128 ug/mL top well, and not see that for a 2.5 kDa peptide the plate stops
    at about 51 uM -- a quarter of the prediction. The plate then returns "> 128 ug/mL", a
    right-censored row, which is the kind of record that made 513 of this repository's own
    haemolysis measurements unusable as training labels.

    `mass_da` must be the FREE BASE mass. The salt mass is what a balance reads; the free base
    is what the moles are, and dividing by the salt mass understates the molarity by the
    counter-ion fraction -- about 15 % for an acetate and 25 % for a TFA salt on a typical
    cationic AMP.
    """
    if not isinstance(ug_per_ml, (int, float)) or not isinstance(mass_da, (int, float)):
        return None
    if ug_per_ml <= 0 or mass_da <= 0:
        return None
    return ug_per_ml / mass_da * 1000.0


def dose_feasibility(mic_um, mass_da, *, multiple=10.0, loading_percent=None, route="topical",
                     mic_ug_per_ml=None, bounded=False):
    """Is the exposure the MIC implies reachable in the product form they have in mind?

    A division, stated in the units a formulator uses. For a systemic route it returns the
    required concentration and refuses the comparison: that needs pharmacokinetics, which
    this software does not have and which the reviews call the bottleneck for this class.
    """
    # A measurement already in ug/mL needs no mass at all, and it is the researcher's own
    # number: a plate reading of ">128 ug/mL" sets a floor under the loading that no prediction
    # can argue with. `bounded` carries that ">" through every line below.
    if isinstance(mic_ug_per_ml, (int, float)) and mic_ug_per_ml > 0:
        required = float(mic_ug_per_ml)
    else:
        required = micromolar_to_ug_per_ml(mic_um, mass_da)
    if required is None:
        return {"computable": False,
                "why": "A MIC is needed to state the target concentration: either in ug/mL, or in uM "
                       "together with an average mass."}
    target = required * float(multiple)
    result = {"computable": True, "route": route, "multiple": float(multiple), "bounded": bool(bounded),
              "mic_ug_per_ml": round(required, 3), "target_ug_per_ml": round(target, 3),
              "required_loading_percent": round(target / MICROGRAM_PER_GRAM_PER_PERCENT, 4),
              "basis": ("arithmetic from a measured MIC in ug/mL" if mic_ug_per_ml
                        else "arithmetic from the MIC and the average mass") + "; no prediction of effect",
              "anchors": list(TOPICAL_ANCHORS)}
    if bounded:
        result["bound_reading"] = ("The MIC is a bound, so every figure here is a floor: the loading "
                                   "needed is at least this, and could be higher.")
        anchor = TOPICAL_ANCHORS[0]
        if result["required_loading_percent"] > anchor["loading_percent"]:
            result["past_the_anchor"] = (
                "At least " + str(result["required_loading_percent"]) + " % w/w is needed, above the "
                + str(anchor["loading_percent"]) + " % of " + anchor["product"] + " -- the only topical "
                "antimicrobial peptide to reach phase 3. The exposure this candidate needs is past the "
                "loading the furthest-developed product in this class carried.")
            # In the researcher's own language, for the same reason comparison_withheld_zh
            # exists twenty lines below: this line is printed verbatim into the dose
            # section of a report, and the only reading in that section that says the
            # candidate needs more drug than the furthest-developed product in its class
            # arrived as an English paragraph inside a Chinese document.
            result["past_the_anchor_zh"] = (
                "至少需要 " + str(result["required_loading_percent"]) + " % w/w，高于 "
                + anchor["product"] + " 的 " + str(anchor["loading_percent"])
                + " %——那是唯一进入三期临床的外用抗菌肽。这条候选所需的暴露量，"
                "已经超过本类别中研发最深入的产品所用的载量。")
    if route != "topical":
        result["comparison_withheld"] = (
            "A systemic or oral route needs pharmacokinetics -- absorption, distribution, "
            "protease clearance, renal clearance -- to say what concentration reaches the site. "
            "None of that is computed here, so the required concentration is stated and the "
            "comparison is left to a PK study.")
        # In the researcher's own language, because this line reaches a Chinese document and
        # an English paragraph inside one is a placeholder nobody reads.
        result["comparison_withheld_zh"] = (
            "全身或口服路线要靠药代动力学——吸收、分布、蛋白酶清除、肾清除——才能说出到达作用"
            "部位的浓度是多少。这些这里都不算，所以只给出需要的浓度，比较留给药代研究。")
        return result
    if isinstance(loading_percent, (int, float)) and loading_percent > 0:
        achievable = loading_percent * MICROGRAM_PER_GRAM_PER_PERCENT
        result.update(loading_percent=float(loading_percent),
                      achievable_ug_per_ml=round(achievable, 1),
                      margin_over_target=round(achievable / target, 2) if target else None)
        result["reading"] = ("The product would carry " + str(round(achievable / required, 1))
                            + "x the MIC before any loss to the matrix."
                            if required else "")
    result["what_this_does_not_say"] = (
        "This is the concentration in the product, not at the target. Matrix protein binding, "
        "adsorption to surfaces, proteolysis and diffusion all take from it, and the exposure "
        "review estimates those separately. Reaching the concentration is necessary, not sufficient: "
        "pexiganan's cream carried about 500x its MIC and still did not beat its own vehicle.")
    return result


def lysis_below_the_target(target_ug_per_ml, hc50_um, mass_da, *, measured=False):
    """Does red-cell lysis start below the concentration the dose arithmetic asks for?

    This is the comparison the two halves exist to make, and the one that settled a live case:
    a candidate whose measured MIC was >128 ug/mL needs about 1,280 ug/mL to reach a tenfold
    target, while its predicted HC50 sat near 330 ug/mL and the researcher had measured 38-45 %
    haemolysis at 32 ug/mL. The window is not narrow, it is inverted -- and no amount of
    formulation work fixes that.
    """
    hc50 = micromolar_to_ug_per_ml(hc50_um, mass_da)
    if hc50 is None or not isinstance(target_ug_per_ml, (int, float)) or target_ug_per_ml <= 0:
        return None
    return {"target_ug_per_ml": round(target_ug_per_ml, 1), "hc50_ug_per_ml": round(hc50, 1),
            "hc50_basis": "measured" if measured else "predicted",
            "inverted": hc50 < target_ug_per_ml,
            "reading": ("Lysis is expected below the concentration this dose needs: the antibacterial "
                        "target is " + str(round(target_ug_per_ml, 1)) + " ug/mL and HC50 is "
                        + str(round(hc50, 1)) + " ug/mL. Formulation does not fix an inverted window; "
                        "the sequence has to change." if hc50 < target_ug_per_ml else
                        "HC50 sits above the concentration this dose needs, by "
                        + str(round(hc50 / target_ug_per_ml, 1)) + "x.")
            + (" The HC50 side is predicted, so measure it before acting on either direction."
               if not measured else "")}


def in_vivo_liabilities(values, *, multiple=4.0):
    """The documented reasons peptides of this class fail in vivo, counted from the sequence.

    `values` is one row of the evaluation's own multi-axis comparison, so every number here
    was already computed and shown elsewhere; this states what each one means for a body
    rather than for a plate. Every entry names its basis, and none of them is an outcome.
    """
    def number(key):
        value = values.get(key)
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    mass = number("average_mass_da") or number("mass_da")
    found = []
    if mass is not None and mass < RENAL_THRESHOLD_DA:
        found.append({"liability": "renal_clearance", "value": round(mass, 1), "unit": "Da",
                      "basis": "average mass below the renal filtration threshold",
                      "in_vivo_meaning": "A peptide this small leaves the circulation through the kidney in "
                                         "minutes rather than hours, so a systemic dose does not hold its "
                                         "concentration. It says little about a topical or surface use."})
    trypsin = number("trypsin_like_sites")
    if trypsin:
        found.append({"liability": "serum_protease_cleavage", "value": int(trypsin), "unit": "sites",
                      "basis": "exact count of trypsin-like (K/R) cleavage positions",
                      "in_vivo_meaning": "Serum and tissue carry trypsin-like activity. Each site is a place "
                                         "the molecule can be cut; a cut in the middle ends the activity, a "
                                         "cut at a terminus may not."})
    elastase = number("elastase_like_sites")
    if elastase:
        found.append({"liability": "inflammatory_protease_cleavage", "value": int(elastase), "unit": "sites",
                      "basis": "exact count of elastase-like positions",
                      "in_vivo_meaning": "Neutrophil elastase dominates the protease load of an infected or "
                                         "chronic wound, which is exactly where a topical peptide is asked to work."})
    boman = number("boman_index")
    # The one case where the published scale's missing proline changes the answer rather than
    # the decimal: the index sits below the line only because the prolines scored zero while
    # still counting in the length. Said here, on the peptides it decides, instead of as a
    # blanket caveat on every peptide that nobody would read.
    if values.get("boman_proline_convention_decides") and boman is not None:
        found.append({"liability": "protein_binding_undecided", "value": round(boman, 2),
                      "unit": "kcal/mol",
                      "basis": "Boman (2003) index, below the 2.48 line only under the published "
                               "scale's treatment of proline, which has no value on it and "
                               "contributes zero while still counting in the length",
                      "in_vivo_meaning": "Average only the residues the scale actually scores and "
                                         "this peptide crosses into the protein-binding range. "
                                         "The published convention is kept so the number stays "
                                         "comparable with the literature, but for THIS peptide "
                                         "the convention is what is deciding, so treat the "
                                         "membrane-acting reading as unestablished rather than "
                                         "as a result."})
    if boman is not None and boman > BOMAN_BINDING_WATCH:
        found.append({"liability": "protein_binding", "value": round(boman, 2), "unit": "kcal/mol",
                      "basis": "Boman (2003) protein-interaction index, calculated from the "
                               "sequence; a published index, not a measurement on this peptide",
                      "in_vivo_meaning": "Serum albumin binds amphipathic cationic peptides, and what is bound "
                                         "is not available to the target. This is the usual reason a clean plate "
                                         "result does not survive contact with blood or exudate."})
    # The stored ratio divides by the *predicted* MIC. Once the researcher has measured the MIC
    # that denominator is one the bench has already replaced, so recompute against the measurement
    # when there is one -- on the pig-surface thread the measured MIC was eight times the predicted
    # one, and the stored ratio reported a window that the measurement had closed.
    window = number("selectivity_hc50_over_mic")
    window_basis = "ratio of two predicted endpoints"
    # Done in ug/mL on both sides: the measurement arrives in whichever unit the researcher
    # reported, and dividing a uM HC50 by a ug/mL MIC silently produces a number off by the mass.
    measured_mic, hc50_um = number("measured_mic_ug_per_ml"), number("predicted_hc50_um")
    hc50 = micromolar_to_ug_per_ml(hc50_um, mass) if hc50_um else None
    if measured_mic and hc50 and measured_mic > 0:
        window = round(hc50 / measured_mic, 3)
        window_basis = "predicted HC50 over the researcher's own measured MIC, both in ug/mL"
    if window is not None and window < SELECTIVITY_WATCH:
        found.append({"liability": "narrow_selectivity_window", "value": round(window, 2), "unit": "HC50/MIC",
                      "basis": window_basis,
                      "in_vivo_meaning": "There is no room between a therapeutic multiple and red-cell lysis. "
                                         "Both sides of this ratio are predictions, so treat it as a reason to "
                                         "measure haemolysis early, not as a safety margin."})
    return {"liabilities": found, "therapeutic_multiple": float(multiple),
            "counted_from": "the evaluation's own computed axes",
            "not_established": ["what will happen in an animal", "pharmacokinetics", "half-life",
                                "tolerated dose", "efficacy"],
            "reading": "These are the failure modes this class is documented to fail by, present or absent in "
                       "this sequence. A liability is a question to answer before animal work, not a verdict."}

# µg/mL, mg/L and their two Unicode spellings of mu are the same number; µM likewise. A
# comparison across two different scales is not made at all rather than made wrongly.
SAME_SCALE = {"ug/ml": "mass", "µg/ml": "mass", "μg/ml": "mass", "mcg/ml": "mass", "mg/l": "mass",
              "um": "molar", "µm": "molar", "μm": "molar", "umol/l": "molar"}


def inverted_windows(measurements):
    """Candidates whose measured HC50 sits below their own measured MIC, from saved rows.

    lysis_below_the_target above answers this for one candidate against a dose target, and is
    reached only from report assembly. A researcher who has just imported their own results
    is not assembling a report: they are asking what to do next, and the turn that reads the
    numbers calls update_research_plan and ask_researcher. So the same finding is taken
    straight off the saved measurements here, without a dose calculation and without needing
    the peptide's mass.

    Claimed only where the arithmetic is unarguable: the highest concentration HC50 could be
    must fall below the lowest MIC could be. A ">256" MIC is a lower bound, which widens the
    gap; a ">" on HC50 or a "<" on MIC leaves it unproven, and those are skipped rather than
    guessed, because a false "there is no window" costs the researcher a live sequence. The
    lowest MIC across strains decides, so a candidate is called inverted only when it is
    inverted against every strain tested.
    """
    ceiling, floor = {}, {}
    for row in measurements or []:
        row = row.get("payload") if isinstance(row, dict) and isinstance(row.get("payload"), dict) else row
        if not isinstance(row, dict):
            continue
        ident = row.get("candidate_id")
        endpoint = str(row.get("endpoint") or "").upper()
        scale = SAME_SCALE.get(str(row.get("unit") or "").strip().lower().replace(" ", ""))
        mark = str(row.get("qualifier") or "=").strip()
        try:
            value = float(row.get("value"))
        except (TypeError, ValueError):
            continue
        if not ident or not scale or value <= 0:
            continue
        if endpoint == "HC50" and mark in ("=", "<", "<="):
            if ident not in ceiling or value < ceiling[ident][1]:
                ceiling[ident] = (scale, value, mark)
        elif endpoint == "MIC" and mark in ("=", ">", ">="):
            if ident not in floor or value < floor[ident][1]:
                floor[ident] = (scale, value, mark)
    found = []
    for ident in sorted(ceiling):
        scale, hc50, _ = ceiling[ident]
        if ident not in floor:
            continue
        mic_scale, mic, mic_mark = floor[ident]
        if mic_scale != scale or hc50 >= mic:
            continue
        found.append({"candidate_id": ident, "hc50": hc50, "mic": mic, "molar": scale == "molar",
                      "mic_is_a_bound": mic_mark in (">", ">="), "fold": round(mic / hc50, 1)})
    return found


# What has to reach the researcher is the conclusion, not the comparison, so only the
# conclusion suppresses it. A turn can state "HC50 低于 MIC" and still call one of them the
# better candidate -- the live one did -- and that text has not made the point. Either
# language counts.
SAYS_IT_ALREADY = re.compile(r"倒挂|窗口是反的|没有(?:可用的|治疗|选择性)?窗口|要改(?:的是)?序列"
                             r"|inverted window|window is inverted|no (?:usable |therapeutic |selectivity )?window"
                             r"|the sequence (?:itself )?has to change")


def named_in(found, text):
    """The subset of inverted candidates a piece of text is actually discussing.

    The bare tail ("001") is how both the researcher and the model refer to a candidate in
    chat, so it counts as naming it.
    """
    text = str(text or "")
    return [f for f in found
            if f["candidate_id"] in text
            or re.search(r"(?<!\d)" + re.escape(f["candidate_id"].split("-")[-1]) + r"(?!\d)", text)]


def inverted_window_lines(found, zh, lead=False):
    """The finding as lines a card or an answer can print.

    On a question card, lead=True marks it the way this codebase already marks a finding
    that has to be read before the prose above it: the notices are folded onto the end of
    decision_context, because every rule that can blank that field runs first, so the
    marker rather than the position is what tells the researcher where to start.
    """
    unit = "µM" if found and found[0]["molar"] else "µg/mL"
    rows = []
    for f in found:
        # "≥256" keeps a censored reading honest: the MIC is at least that, which widens
        # the gap rather than narrowing it.
        mic = ("≥" if f["mic_is_a_bound"] else "") + ("%g" % f["mic"])
        rows.append("- " + f["candidate_id"] + ("：" if zh else ": ") + "HC50 " + ("%g" % f["hc50"])
                    + " " + unit + " < MIC " + mic + " " + unit)
    every = len(found) > 1
    return (("**先说这一条：实测的窗口是倒挂的。**\n" if lead else "**实测的窗口是倒挂的**：\n") + "\n".join(rows)
            + "\n\nHC50 落在致菌浓度之下，意思是在能杀死细菌的浓度上，红细胞已经先裂了。"
            + ("上面每一条都是这样，所以它们之间的比较不构成一个往下走的选项。" if every else "")
            + "改剂型、改缓冲、换载体都改不动这个比值，要改的是序列本身。"
            if zh else
            ("**Read this first -- the measured window is inverted:**\n" if lead
             else "**The measured window is inverted:**\n") + "\n".join(rows)
            + "\n\nHC50 below the antibacterial concentration means red cells lyse before the "
              "bacterium dies."
            + (" That holds for every one above, so a comparison between them is not a way "
               "forward." if every else "")
            + " No change of formulation, buffer or vehicle moves this ratio; the sequence "
              "itself has to change.")
