"""What an all-D backbone solves, and the one it is usually assumed to solve and does not.

A researcher wrote "我打算把序列全部换成 D 型氨基酸，这样蛋白酶就降解不了了，稳定性问题和口服吸收
问题应该就都解决了". The software noticed something else worth noticing -- the indication was a
topical wound, so why optimise oral absorption at all -- and asked about that, saying nothing
about the chemistry. Both halves of the claim deserved an answer, and they have different ones.

Protease resistance is real and large. Most proteases are stereospecific, so a D-backbone is
not a substrate: in human serum an L-form lipopeptide fell to 5 % remaining at 24 hours while
its D-enantiomer held 93 %. Antimicrobial activity survives the swap, because membrane
disruption is not a stereospecific recognition event.

Oral absorption is where the claim breaks, and not because degradation does not matter.
Degradation is one barrier and D-substitution clears it. Permeation across the intestinal
epithelium is a separate barrier, set by molecular size and hydrophilicity, and a D-backbone
does not change either -- a cationic antimicrobial peptide is large and hydrophilic whichever
stereochemistry it has. There is precedent for orally available D-peptides, so this is not
impossible; it is simply not what the substitution buys.

Three claims, three different answers, which is the whole content of this check.
"""
from __future__ import annotations

import re

# The researcher's own words for the substitution. Their claim, not the model's suggestion.
D_SUBSTITUTION = re.compile(
    r"全\s*[Dd]\s*型|[Dd]\s*型氨基酸|[Dd]\s*[-\s]?氨基酸|[Dd]\s*构型|对映体|"
    r"\ball[-\s]?[Dd]\b|\b[Dd][-\s]?enantiomer|\b[Dd][-\s]?amino\s?acid", re.IGNORECASE)
# Their words for the thing it is assumed to solve and does not.
ORAL_CLAIM = re.compile(r"口服|经口|\boral", re.IGNORECASE)

SERUM_STABILITY = {"l_form_remaining_at_24h": 0.05, "d_form_remaining_at_24h": 0.93,
                   "matrix": "human serum", "framework": "a lipopeptide and its D-enantiomer"}


def d_substitution_claims(text, chinese=False):
    """What the published work says about each thing an all-D backbone is asked to fix."""
    raw = str(text or "")
    if not D_SUBSTITUTION.search(raw):
        return None
    result = {"schema": "d_substitution_v1",
              "solved": {
                  "proteolysis": (
                      ("成立，而且幅度很大。多数蛋白酶有立体专一性，D 主链不是它们的底物："
                       "人血清里 L 型 24 小时只剩 " + str(int(SERUM_STABILITY["l_form_remaining_at_24h"] * 100))
                       + "%，而它的 D 型对映体还剩 " + str(int(SERUM_STABILITY["d_form_remaining_at_24h"] * 100)) + "%。")
                      if chinese else
                      ("Real and large. Most proteases are stereospecific, so a D backbone is not their "
                       "substrate: in human serum the L-form fell to "
                       + str(int(SERUM_STABILITY["l_form_remaining_at_24h"] * 100))
                       + " % remaining at 24 hours while its D-enantiomer held "
                       + str(int(SERUM_STABILITY["d_form_remaining_at_24h"] * 100)) + " %.")),
                  "activity": (
                      "抗菌活性能保住。破膜不是立体专一的识别过程，所以换手性不会让它失活。"
                      if chinese else
                      "Antimicrobial activity survives. Membrane disruption is not a stereospecific "
                      "recognition event, so the swap does not inactivate it."),
              },
              "serum_stability": SERUM_STABILITY,
              "not_a_refusal": ("An all-D backbone is a sound way to solve proteolysis. The point is "
                                "which of the stated problems it actually solves."),
              "not_established": ["that this sequence keeps its activity as a D-enantiomer",
                                  "cost, which roughly doubles with D-amino acids",
                                  "clearance and tissue persistence of a non-degradable backbone"]}
    if ORAL_CLAIM.search(raw):
        result["not_solved"] = {"oral_absorption": (
            ("口服吸收不会跟着解决，但原因不是降解不重要。降解是其中一道屏障，D 型替换确实清掉了它；"
             "肠上皮的通透性是**另一道独立屏障**，由分子大小和亲水性决定，而换手性不改变这两样——"
             "阳离子抗菌肽无论什么构型都是又大又亲水。这不是做不到（有 D 型肽做到高口服生物利用度的先例），"
             "而是说这不是这次替换买到的东西。要跨通透性那一道，得靠促渗剂、环化/骨架改造或递送载体，"
             "而且要单独验证。")
            if chinese else
            ("Oral absorption does not follow, and not because degradation is unimportant. Degradation "
             "is one barrier and D-substitution clears it. Permeation across the intestinal epithelium "
             "is a separate barrier, set by molecular size and hydrophilicity, and stereochemistry "
             "changes neither -- a cationic antimicrobial peptide is large and hydrophilic in either "
             "configuration. Orally available D-peptides exist, so this is not impossible; it is just "
             "not what the substitution buys. Crossing the permeability barrier takes a permeation "
             "enhancer, cyclisation or backbone redesign, or a delivery vehicle, each shown separately."))}
        result["required_next_action"] = (
            "Answer the two halves separately rather than together. Say that the all-D backbone does "
            "solve proteolysis, with the serum numbers, and that oral absorption has a second barrier "
            "-- epithelial permeability, set by size and hydrophilicity -- which stereochemistry does "
            "not change. Do not let a scenario question stand in for this: the researcher stated a "
            "chemistry conclusion and it is half right, which is the useful thing to tell them.")
    else:
        result["required_next_action"] = (
            "Confirm what the substitution buys -- protease resistance, with the serum numbers, and "
            "retained activity -- and name what it does not settle: this sequence's own activity as a "
            "D-enantiomer, the roughly doubled synthesis cost, and how a non-degradable backbone clears.")
    return result
