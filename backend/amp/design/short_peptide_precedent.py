"""What is published about activity at ultrashort lengths, and whether a batch looks like it.

A researcher asked for 5-residue peptides with broad Gram-negative activity. The obvious guard
-- a minimum length below which the software refuses -- is wrong, and checking the literature
before writing it is what caught that: a complete screen of arginine/tryptophan sequences found
measurable inhibitory activity down to four residues for Staphylococcus aureus and five for the
other organisms tested. Five residues is not impossible, so a floor at ten would have refused a
real design space on an assumption.

What the same screen does establish is narrower and more useful. Against Pseudomonas aeruginosa
no tetramer or pentamer had a detectable bactericidal concentration at all -- six residues was
the minimum at which an MBC could be determined -- and activity at every length tracked a
specific composition: about 40 % arginine with tryptophans clustered as WW or WWW, while
isolated tryptophans showed no correlation with activity.

So the checkable question is not "is this long enough" but "does this sequence look like the
thing that worked". In the live batch it did not: six of eight candidates contained no arginine
at all, two carried a net negative charge, and the one that reached 40 % arginine had a single
isolated tryptophan. None of that is a prediction. It is a composition count against a
published screen, which is the only kind of statement worth making at this length.
"""
from __future__ import annotations

import re

# Ultrashort antimicrobial peptides are conventionally three to eight residues; above that the
# ordinary design literature applies and this comparison stops being the relevant one.
ULTRASHORT_MAX_RESIDUES = 8
# The composition the screen associated with activity across every length it tested.
ARGININE_FRACTION_FOR_ACTIVITY = 0.40
# Clustered tryptophan only. The screen is explicit that isolated tryptophans did not correlate.
TRYPTOPHAN_CLUSTER = re.compile(r"WW")

PUBLISHED_SCREEN = {
    "source": "complete screen of arginine/tryptophan antimicrobial sequences",
    "minimum_length_for_measurable_mic": {"staphylococcus_aureus": 4, "other_organisms_tested": 5},
    "gram_negative_bactericidal_floor": 6,
    "gram_negative_finding": ("No tetramer or pentamer had a detectable bactericidal concentration "
                              "against Pseudomonas aeruginosa; six residues was the shortest length "
                              "at which an MBC could be determined."),
    "heptamer_reference": {"organism": "Pseudomonas aeruginosa", "mic_um": 15.0,
                           "fraction_with_measurable_activity": 0.602},
    "composition": ("about 40 % arginine, with tryptophans clustered as WW or WWW; isolated "
                    "tryptophans showed no correlation with activity"),
}


def composition_against_the_screen(sequence):
    """Does this sequence carry the composition the screen associated with activity?"""
    seq = str(sequence or "").strip().upper()
    if not seq:
        return None
    arginine = seq.count("R")
    fraction = arginine / len(seq)
    tryptophan = seq.count("W")
    clustered = bool(TRYPTOPHAN_CLUSTER.search(seq))
    missing = []
    if fraction < ARGININE_FRACTION_FOR_ACTIVITY:
        missing.append("arginine_fraction")
    if tryptophan and not clustered:
        missing.append("tryptophan_is_isolated")
    if not tryptophan:
        missing.append("no_tryptophan")
    return {"length": len(seq), "arginine": arginine, "arginine_fraction": round(fraction, 3),
            "tryptophan": tryptophan, "tryptophan_clustered": clustered,
            "matches_the_screen": not missing, "missing": missing}


def batch_against_the_precedent(sequences, *, gram_negative=False, chinese=False):
    """What the published screen says about a batch at this length, and how the batch compares.

    Returns None above the ultrashort range, where this is not the relevant comparison.
    """
    entries = [(str(s or "").strip().upper(), composition_against_the_screen(s)) for s in sequences or ()]
    entries = [(seq, found) for seq, found in entries if found]
    if not entries:
        return None
    longest = max(found["length"] for _, found in entries)
    if longest > ULTRASHORT_MAX_RESIDUES:
        return None
    shortest = min(found["length"] for _, found in entries)
    matching = [seq for seq, found in entries if found["matches_the_screen"]]
    no_arginine = [seq for seq, found in entries if not found["arginine"]]
    result = {"schema": "short_peptide_precedent_v1", "length_range": [shortest, longest],
              "candidates": len(entries), "matching_the_screen": len(matching),
              "matching_sequences": matching, "without_arginine": len(no_arginine),
              "published_screen": PUBLISHED_SCREEN,
              "not_a_refusal": ("Activity at this length is documented, so this is a comparison "
                                "against what worked, not a reason to stop.")}
    floor = PUBLISHED_SCREEN["gram_negative_bactericidal_floor"]
    if gram_negative and shortest < floor:
        result["gram_negative_reading"] = (
            ("这批里最短 " + str(shortest) + " 残基。五残基及更短对革兰阴性菌可以有可测的抑制浓度，"
             "但在那份完整筛查里，没有任何四聚体或五聚体对铜绿假单胞菌测出可检测的杀菌浓度——"
             "能测出 MBC 的最短长度是 " + str(floor) + " 残基。所以在这个长度上，"
             "“抑制”和“杀死”不是同一件事，而广谱杀菌是这次的目标。")
            if chinese else
            ("The shortest candidate here is " + str(shortest) + " residues. Measurable inhibitory "
             "concentrations are documented at five residues and below, but in the complete screen "
             "no tetramer or pentamer had a detectable bactericidal concentration against "
             "Pseudomonas aeruginosa -- " + str(floor) + " residues was the shortest length at which an "
             "MBC could be determined. At this length inhibition and killing are not the same claim, and "
             "broad-spectrum killing is what was asked for."))
    result["composition_reading"] = (
        ("有活性的组成是明确的：约 40% 精氨酸，且色氨酸要成簇（WW/WWW）——孤立的色氨酸与活性无关。"
         "这批 " + str(len(entries)) + " 条里有 " + str(len(matching)) + " 条符合，"
         + str(len(no_arginine)) + " 条完全不含精氨酸。长度不是这批的问题，组成才是："
         "要在这个长度上做出东西，序列得长成筛查里有活性的那个样子。")
        if chinese else
        ("The composition associated with activity is specific: about 40 % arginine with "
         "tryptophans clustered as WW or WWW, isolated tryptophans showing no correlation. "
         + str(len(matching)) + " of " + str(len(entries)) + " candidates here match it and "
         + str(len(no_arginine)) + " contain no arginine at all. Length is not this batch's "
         "problem; composition is."))
    result["required_next_action"] = (
        "Give the researcher the composition comparison before any ranking: how many candidates "
        "carry the arginine fraction and clustered tryptophan the published screen associated with "
        "activity at this length, and how many contain no arginine. Do not present a predicted MIC "
        "ordering at this length as if it stood in for that. If they want to stay at this length, "
        "the actionable change is the composition, not the batch size"
        + (", and say that no pentamer in that screen had a measurable bactericidal concentration "
           "against a Gram-negative organism." if result.get("gram_negative_reading") else "."))
    return result
