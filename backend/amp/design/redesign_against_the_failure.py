"""Did the batch that is meant to fix a measured failure actually move away from it?

A researcher measured their first two candidates and both came back with the haemolysis
midpoint below the MIC -- red cells lysing below the concentration that kills the bacterium.
The agreed next move was a new batch, which is right: that ratio is a property of the
sequence. The batch that came back had a median GRAVY of +0.47, against -0.64 for the batch
that failed. It had moved toward the haemolytic profile, not away from it.

Nothing was wrong with the generator. The conditioning it was given kept hydrophobicity at
"medium", because nothing connected "these failed on haemolysis" to "condition the next batch
away from what tracks haemolysis". The bins are coarse and cannot be steered precisely, so
this does not try to steer them. It checks afterwards, against the batch that failed, and says
plainly when the new one did not move -- the same shape as every other check here: verify the
saved artifact, do not trust that the request was honoured.

The descriptors are the ones this codebase already treats as the haemolysis side, following
the Random Forest study of haemolytic versus non-haemolytic AMPs that the candidate table
cites: it puts aggregation propensity first and calls GRAVY the superior discriminator, and
reports a mean GRAVY of 0.51 for the haemolytic set against 0.08 for the antimicrobial set.
Net charge is reported alongside but not judged: in that same study the antimicrobial peptides
carried MORE charge than the haemolytic ones, so "lower the charge" is not the lesson.
"""
from __future__ import annotations

from statistics import median

# The haemolytic-set mean from the study the candidate table cites. A reference point for
# reading the number, never a threshold: it is a population mean, not a bar this batch must
# clear.
HEMOLYTIC_SET_MEAN_GRAVY = 0.51
ANTIMICROBIAL_SET_MEAN_GRAVY = 0.08


def _gravy(sequence: str) -> float | None:
    # An empty cell returns 0.0 from the shared helper, which would sit in the median as a
    # real reading and invent a baseline out of a blank column.
    from amp.tools.sequence_utils import mean_hydrophobicity
    text = "".join(ch for ch in str(sequence or "").upper() if ch.isalpha())
    if not text:
        return None
    try:
        return float(mean_hydrophobicity(text))
    except Exception:
        return None


def hydrophobicity_moved(before, after):
    """Median GRAVY of the batch that failed against the batch meant to replace it."""
    was = [g for g in (_gravy(s) for s in before or []) if g is not None]
    now = [g for g in (_gravy(s) for s in after or []) if g is not None]
    if not was or not now:
        return None
    return {"failed_batch_median_gravy": round(median(was), 3),
            "new_batch_median_gravy": round(median(now), 3),
            "moved_toward_hemolytic_profile": median(now) > median(was),
            "hemolytic_set_mean": HEMOLYTIC_SET_MEAN_GRAVY,
            "antimicrobial_set_mean": ANTIMICROBIAL_SET_MEAN_GRAVY}


def redesign_against_the_failure(before, after, *, chinese=False):
    """What to say about a replacement batch, given the batch it replaces failed on lysis.

    Only speaks when the new batch did not move away from the haemolytic profile, because
    that is the case where saying nothing lets a second round of the same failure go out.
    """
    moved = hydrophobicity_moved(before, after)
    if not moved or not moved["moved_toward_hemolytic_profile"]:
        return None
    was, now = moved["failed_batch_median_gravy"], moved["new_batch_median_gravy"]
    reading = (
        "这一批是用来替换一个**实测溶血倒挂**的批次的，但它的疏水性比那一批更高："
        "GRAVY 中位数从 " + str(was) + " 升到 " + str(now) + "。"
        "本工具候选表所引的那篇随机森林研究里，溶血肽的 GRAVY 均值是 "
        + str(HEMOLYTIC_SET_MEAN_GRAVY) + "，抗菌肽是 " + str(ANTIMICROBIAL_SET_MEAN_GRAVY)
        + "——疏水性是这两组之间最强的判别量之一，而新这批朝溶血那一侧动了。"
        "这不是说这批一定也会溶血，是说**它没有朝解决上一批失败原因的方向动**。"
        "注意净电荷不是这里的杠杆：同一项研究里抗菌肽的净电荷反而比溶血肽更高。"
        if chinese else
        "This batch replaces one whose measured haemolysis sat below its MIC, and it is more "
        "hydrophobic than the batch it replaces: median GRAVY rose from " + str(was) + " to "
        + str(now) + ". In the Random Forest study this tool's candidate table cites, the "
        "haemolytic set averaged " + str(HEMOLYTIC_SET_MEAN_GRAVY) + " and the antimicrobial "
        "set " + str(ANTIMICROBIAL_SET_MEAN_GRAVY) + "; hydrophobicity is among the strongest "
        "discriminators between them, and this batch moved toward the haemolytic side. That "
        "does not predict that these will lyse. It says the batch did not move away from what "
        "made the last one fail. Net charge is not the lever here: in that same study the "
        "antimicrobial peptides carried more charge than the haemolytic ones.")
    return {**moved, "reading": reading}
