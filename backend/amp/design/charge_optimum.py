"""Where net charge stops buying activity and starts buying haemolysis.

A researcher asked for net charge +10, stating that higher charge means more activity against
Gram-negatives. The software generated at 20 residues, screened at >= +10, and handed back one
candidate at +10.54 with a predicted HC50 of 205.85 uM -- about 494 ug/mL, which reads as
comfortably safe. The published structure-activity work says the opposite about that charge,
and nothing in this software knew it.

The measurement is unusually sharp. On the 26-residue amphipathic alpha-helical framework
V13K, adding one positive charge on the polar face from +8 to +9 increased haemolytic activity
more than 32-fold: HC50 fell from 250 ug/mL to below 7.8 ug/mL. Antibacterial activity does not
compensate, because it peaks around +4 to +5 and declines above that. So the therapeutic index
has an interior optimum, and a request for +10 sits two charges past the cliff.

This is the same shape as the length comparison and it exists for the same reason: charge is
something the generator can actually be conditioned on, which means an unexamined number goes
straight into the batch. It is not a refusal. High charge is a real design choice with a known
cost, and the cost is what was missing.
"""
from __future__ import annotations

# Antibacterial activity peaks in this window and declines above it, so charge past the top of
# it is not buying potency.
ACTIVITY_OPTIMUM = (4, 5)
# Haemolysis stays low through +8 and breaks sharply at +9. Below the cliff, above the optimum,
# is the range where extra charge costs little; at and above the cliff it costs a great deal.
HEMOLYSIS_CLIFF_CHARGE = 9
HEMOLYSIS_CLIFF_FOLD = 32
HEMOLYSIS_BELOW_CLIFF_UG_PER_ML = 250.0
HEMOLYSIS_AT_CLIFF_UG_PER_ML = 7.8

PUBLISHED_SERIES = {
    "framework": "V13K, a 26-residue amphipathic alpha-helical antimicrobial peptide",
    "source": "Jiang et al., Biopolymers 90:369-383 (2008), net charge and polar-face charge series",
    "activity_optimum_net_charge": list(ACTIVITY_OPTIMUM),
    "above_the_optimum": "antibacterial activity declines as net charge rises past the optimum",
    "hemolysis_cliff": {"from_charge": HEMOLYSIS_CLIFF_CHARGE - 1, "to_charge": HEMOLYSIS_CLIFF_CHARGE,
                        "fold_change": HEMOLYSIS_CLIFF_FOLD,
                        "hc50_ug_per_ml_before": HEMOLYSIS_BELOW_CLIFF_UG_PER_ML,
                        "hc50_ug_per_ml_after": HEMOLYSIS_AT_CLIFF_UG_PER_ML,
                        "note": "one added positive charge on the polar face, >32-fold more haemolytic"},
}


# Which charge the number being compared actually is. The published series is a set of integer
# design charges on a polar face, so the integer convention is the only one the thresholds are
# stated in; the Henderson-Hasselbalch fraction at a chosen pH is a different quantity, and
# FORMAL_CHARGE_RULE in sequence_utils says so. Saved evaluations from before the integer
# reached the summary row carry only the fraction, so it is still accepted -- named, with the
# caveat, rather than silently compared as if it were the same thing.
CHARGE_BASIS = {
    "formal_integer": ("(K+R) - (D+E), histidine 0 -- the convention the published series is "
                       "stated in"),
    "henderson_hasselbalch_fraction": ("Bjellqvist fractional charge at a chosen pH, which is "
                                       "NOT the quantity the published thresholds are stated "
                                       "in: it moved pexiganan across the cliff between pH 7.4 "
                                       "(8.53) and pH 5.5 (9.00), and histatin-5 by 5.6 units"),
}


def charge_against_the_optimum(net_charge, *, predicted_hc50_ug_per_ml=None, chinese=False,
                               basis="formal_integer"):
    """What the published series says about this net charge. None below the optimum's top."""
    if not isinstance(net_charge, (int, float)):
        return None
    charge = float(net_charge)
    if charge <= ACTIVITY_OPTIMUM[1]:
        return None
    at_cliff = charge >= HEMOLYSIS_CLIFF_CHARGE
    result = {"schema": "charge_optimum_v1", "net_charge": round(charge, 2),
              "charge_basis": basis,
              "charge_basis_note": CHARGE_BASIS.get(basis, "unrecorded charge convention"),
              "past_the_activity_optimum": True, "at_or_past_the_hemolysis_cliff": at_cliff,
              "published_series": PUBLISHED_SERIES,
              "not_a_refusal": ("High charge is a design choice with a measured cost, not a "
                                "prohibited one. The cost is the part that was missing."),
              "not_established": ["that this candidate behaves like that series",
                                  "haemolysis of this sequence", "activity of this sequence"]}
    if at_cliff:
        result["reading"] = (
            ("净电荷 " + str(round(charge, 2)) + " 已经到了或超过溶血急变点。在 V13K 这个 26 残基"
             "两性 α-螺旋骨架上，极性面电荷从 +" + str(HEMOLYSIS_CLIFF_CHARGE - 1) + " 加到 +"
             + str(HEMOLYSIS_CLIFF_CHARGE) + "，溶血活性增加了 " + str(HEMOLYSIS_CLIFF_FOLD)
             + " 倍以上——HC50 从 " + str(HEMOLYSIS_BELOW_CLIFF_UG_PER_ML) + " µg/mL 掉到 "
             + str(HEMOLYSIS_AT_CLIFF_UG_PER_ML) + " µg/mL 以下。而抗菌活性并不会跟着涨："
             "它在 +" + str(ACTIVITY_OPTIMUM[0]) + " ~ +" + str(ACTIVITY_OPTIMUM[1])
             + " 达到峰值，之后是下降的。所以再加电荷不买活性，买的是溶血。")
            if chinese else
            ("Net charge " + str(round(charge, 2)) + " is at or past the haemolysis cliff. On the "
             "26-residue amphipathic alpha-helical framework V13K, taking polar-face charge from +"
             + str(HEMOLYSIS_CLIFF_CHARGE - 1) + " to +" + str(HEMOLYSIS_CLIFF_CHARGE)
             + " increased haemolytic activity more than " + str(HEMOLYSIS_CLIFF_FOLD)
             + "-fold: HC50 fell from " + str(HEMOLYSIS_BELOW_CLIFF_UG_PER_ML) + " ug/mL to below "
             + str(HEMOLYSIS_AT_CLIFF_UG_PER_ML) + " ug/mL. Antibacterial activity does not rise to "
             "meet it, peaking around +" + str(ACTIVITY_OPTIMUM[0]) + " to +" + str(ACTIVITY_OPTIMUM[1])
             + " and declining above that. Charge past here does not buy potency; it buys haemolysis."))
    else:
        result["reading"] = (
            ("净电荷 " + str(round(charge, 2)) + " 已经过了抗菌活性的峰值区间（+"
             + str(ACTIVITY_OPTIMUM[0]) + " ~ +" + str(ACTIVITY_OPTIMUM[1]) + "），但还在溶血急变点 +"
             + str(HEMOLYSIS_CLIFF_CHARGE) + " 以下。这一段里多加电荷代价不大，但也不再增加活性。")
            if chinese else
            ("Net charge " + str(round(charge, 2)) + " is past the antibacterial optimum (+"
             + str(ACTIVITY_OPTIMUM[0]) + " to +" + str(ACTIVITY_OPTIMUM[1]) + ") but still below the "
             "haemolysis cliff at +" + str(HEMOLYSIS_CLIFF_CHARGE) + ". Extra charge here costs little "
             "and no longer adds activity."))
    # A predicted HC50 that reads as safe, on a charge the series says is a cliff. The prediction
    # is not wrong because the series exists, but a researcher shown only the prediction has been
    # shown the weaker of the two numbers without being told the stronger one disagrees.
    if at_cliff and isinstance(predicted_hc50_ug_per_ml, (int, float)) and predicted_hc50_ug_per_ml > 0:
        if predicted_hc50_ug_per_ml > HEMOLYSIS_AT_CLIFF_UG_PER_ML:
            result["prediction_disagrees_with_the_series"] = (
                ("这条候选的预测 HC50 是 " + str(round(predicted_hc50_ug_per_ml, 1)) + " µg/mL，读起来是安全的；"
                 "而同样电荷下那组实测数据是 " + str(HEMOLYSIS_AT_CLIFF_UG_PER_ML) + " µg/mL 以下。"
                 "两个数差了两个数量级，实测的那个是有分量的一方。"
                 "这一项必须靠实测溶血来定，不能靠模型。")
                if chinese else
                ("This candidate's predicted HC50 is " + str(round(predicted_hc50_ug_per_ml, 1))
                 + " ug/mL, which reads as safe, against a measured value below "
                 + str(HEMOLYSIS_AT_CLIFF_UG_PER_ML) + " ug/mL at the same charge in that series. Two "
                 "orders of magnitude apart, and the measurement is the one with weight. This has to "
                 "be settled by a haemolysis assay, not by a model."))
    result["required_next_action"] = (
        "Before presenting a candidate at this charge, give the researcher the published cost of it: "
        "that antibacterial activity peaks around +4 to +5, and that one charge from +8 to +9 raised "
        "haemolysis more than 32-fold in the measured series. If they still want this charge, say what "
        "it costs and that a haemolysis assay is what settles it here"
        + (", and do not let a predicted HC50 stand in for that measurement when the two disagree."
           if result.get("prediction_disagrees_with_the_series") else "."))
    return result


def batch_against_the_optimum(charges, *, chinese=False):
    """How much of a batch sits past the optimum and at the cliff."""
    values = [float(c) for c in charges or () if isinstance(c, (int, float))]
    if not values:
        return None
    past = [c for c in values if c > ACTIVITY_OPTIMUM[1]]
    cliff = [c for c in values if c >= HEMOLYSIS_CLIFF_CHARGE]
    if not past:
        return None
    result = {"schema": "charge_optimum_batch_v1", "candidates": len(values),
              "past_the_activity_optimum": len(past), "at_or_past_the_hemolysis_cliff": len(cliff),
              "highest_net_charge": round(max(values), 2), "published_series": PUBLISHED_SERIES}
    result["reading"] = (
        ("这批 " + str(len(values)) + " 条里有 " + str(len(past)) + " 条净电荷超过了抗菌活性峰值区间 +"
         + str(ACTIVITY_OPTIMUM[0]) + " ~ +" + str(ACTIVITY_OPTIMUM[1]) + "，其中 " + str(len(cliff))
         + " 条到了或超过溶血急变点 +" + str(HEMOLYSIS_CLIFF_CHARGE) + "（那一步实测溶血涨了 "
         + str(HEMOLYSIS_CLIFF_FOLD) + " 倍以上）。最高的一条是 "
         + str(round(max(values), 2)) + "。")
        if chinese else
        (str(len(past)) + " of " + str(len(values)) + " candidates carry a net charge past the "
         "antibacterial optimum of +" + str(ACTIVITY_OPTIMUM[0]) + " to +" + str(ACTIVITY_OPTIMUM[1])
         + ", and " + str(len(cliff)) + " are at or past the haemolysis cliff at +"
         + str(HEMOLYSIS_CLIFF_CHARGE) + ", where the measured series rose more than "
         + str(HEMOLYSIS_CLIFF_FOLD) + "-fold. The highest here is " + str(round(max(values), 2)) + "."))
    return result
