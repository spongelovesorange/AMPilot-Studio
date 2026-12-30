"""Whether what the generator is being conditioned on survives where the peptide has to work.

A researcher asked for an inhaled peptide against Pseudomonas aeruginosa. The turn set the
generation condition to 偏净正电 and offered, as one option, 允许更高的正电 -- and the matrix
profile for airway mucus, which this software already holds and which its own keyword matcher
resolves from the word 雾化, says:

    痰液是一层多聚阴离子凝胶——黏蛋白、坏死中性粒细胞释放的 DNA 和 F-肌动蛋白——会直接结合
    阳离子肽把它拿走。100 µg/mL 的肽在 10% CF 痰里对铜绿假单胞菌只降了约 50%，在原液痰里
    三条受试肽全部无活性。肉汤 MIC 不能外推到这里。

Sixteen candidates were about to be generated for a property the destination neutralises,
with the refutation sitting in the database under the matrix the message had already named.

This does not block a run. Positive charge is still a reasonable starting point for a
Gram-negative target, whose outer membrane is anionic too, and the researcher may well want
it. What it cannot be is silent: the batch is being biased toward a property whose benefit
stops at the matrix, and that is a fact about the destination, not a prediction about any
candidate.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# The mechanism this check is about: a polyanion in the matrix binds the cationic peptide and
# takes it out of play. Ionic strength alone is not it -- saline carries that too, and salt is
# already the assay-condition table's own row -- so keying on it fired on a buffer a peptide is
# measured in and called it a destination.
CHARGE_NEUTRALISING = {"anionic_protein_masking"}
CATIONIC_BINS = {"positive", "high_positive"}
# Above this, monovalent salt alone measurably costs many cationic peptides their potency.
SALT_THAT_COSTS_ACTIVITY_MM = 50.0


def conditioning_against_the_destination(condition: Dict[str, Any],
                                         matrices: List[Any],
                                         chinese: bool = True) -> Optional[Dict[str, Any]]:
    """The tension between a generation condition and the matrix it is destined for."""
    charge_bin = str((condition or {}).get("charge_bin") or "")
    if charge_bin not in CATIONIC_BINS:
        return None
    for matrix in matrices or []:
        stressors = set(getattr(matrix, "dominant_stressors", ()) or ())
        if not stressors & CHARGE_NEUTRALISING:
            continue
        salt = getattr(matrix, "monovalent_mM", None)
        salty = isinstance(salt, (int, float)) and salt > SALT_THAT_COSTS_ACTIVITY_MM
        # Neither the matrix nor the target is hard-coded. An earlier draft said the benefit
        # "stops at the mucus" and called the target Gram-negative, both of which are wrong the
        # moment the same check fires on a food matrix or a Gram-positive target.
        name = getattr(matrix, "name_zh" if chinese else "name_en", "") or ""
        note = getattr(matrix, "notes_zh" if chinese else "notes_en", "") or ""
        high = "高" if charge_bin == "high_positive" else ""
        food_profile = getattr(matrix, "key", "") == "food_matrix"

        if chinese:
            salt_clause = ("该参考情景假设单价盐为 %g mM，高于本评审使用的 %g mM 盐敏感性提示值；"
                           % (salt, SALT_THAT_COSTS_ACTIVITY_MM)) if salty else ""
            reading = ("这一批的生成条件是" + high + "净正电。当前评审采用的参考情景是" + name + "。"
                       + salt_clause
                       + "该情景提示基质可能结合阳离子肽。这些是假设的参考条件，不是你提供或测量的使用条件；"
                       + ("尤其不能把湿态食品的盐浓度直接当作干燥表面的条件。" if food_profile else "")
                       + "正电仍可能是合理起点，"
                       "这不是叫你别这么做，但肉汤里测出来的 MIC 不能外推过去。"
                       "应按实际基质、含水状态和使用方式验证，不能仅凭这个情景继续增加电荷。")
            not_a_prediction = "这是参考情景的假设，不是实测使用条件，也不是对任何一条候选的预测。"
        else:
            salt_clause = (" This reference profile assumes %g mM monovalent salt, above the %g mM "
                           "salt-sensitivity flag used in this review."
                           % (salt, SALT_THAT_COSTS_ACTIVITY_MM)) if salty else ""
            reading = ("This batch is being conditioned on " + high.replace("高", "high ")
                       + "net positive charge. The reference profile used for this review is " + name + "."
                       + salt_clause
                       + " It flags possible binding of cationic peptides by the matrix. These are "
                       "reference assumptions, not conditions supplied or measured for your use case. "
                       + ("In particular, an aqueous food profile does not establish conditions on a dry surface. " if food_profile else "")
                       + "Positive charge may remain a reasonable starting point, but broth MIC does not "
                       "establish activity in the intended coating. Check the actual matrix, moisture and "
                       "use conditions before changing charge or choosing a formulation.")
            not_a_prediction = ("Reference-profile assumptions, not measured use conditions or a prediction "
                                "about any candidate.")

        return {"matrix": getattr(matrix, "key", ""), "matrix_name": name,
                "charge_bin": charge_bin, "stressors": sorted(stressors & CHARGE_NEUTRALISING),
                "conditions_basis": "reference_profile_assumptions",
                "monovalent_mM": salt, "what_the_matrix_says": note,
                "reading": reading, "not_a_prediction": not_a_prediction}
    return None
