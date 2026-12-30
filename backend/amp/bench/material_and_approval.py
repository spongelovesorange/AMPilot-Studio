"""How much peptide a plan actually consumes, and what has to be approved before it runs.

A researcher with a well-equipped lab asked for the most complete plan possible and said not
to consider their constraints. The plan that came back ran from design to animal work and
never mentioned the two things that would actually set its schedule: that animal work cannot
begin until an ethics committee approves it, and that nobody had computed how many milligrams
the plan needed. Equipment was never the constraint. These two are, and both are arithmetic
or a precondition -- neither needs a model to guess at it.

The useful part is that they are the same step. An animal protocol application asks for the
species, the dose, the group size and the dosing schedule; those four numbers are exactly the
ones that determine the material requirement. So the quantity is computable at the moment the
application is written, and a plan that has not fixed them has not yet reached the point where
either question can be answered.

Nothing here predicts an outcome. The consumption figures are multiplications over stated
volumes, and the yield is a planning figure with its range attached, not a promise.
"""
from __future__ import annotations

import re

from .synthesis_order import GRAM_SCALE_MG

# CLSI M07 broth microdilution: 96-well plate, 100 uL per well, two-fold serial dilution.
WELL_VOLUME_ML = 0.1
# Summed across a two-fold series the wells below the top one add up to roughly one more top
# well, so a full series consumes about twice the top-well amount.
SERIES_FACTOR = 2.0
# Stock preparation, pipetting losses and plate dead volume. Under-ordering peptide by this
# factor is the common way a panel runs out halfway through its isolates.
DEAD_VOLUME_FACTOR = 3.0
# Standard laboratory mouse, 20-30 g.
MOUSE_MASS_KG = 0.025
# Isolated yield after preparative HPLC for a well-behaved synthetic peptide, as a fraction of
# theoretical. Commonly reported in the 0.15-0.40 range; the midpoint is a planning default and
# a difficult sequence -- long, aggregation-prone, or needing disulfide folding -- lands lower.
SPPS_ISOLATED_YIELD = 0.25
ISOLATED_YIELD_RANGE = (0.15, 0.40)


def approval_precedes_animal_work(chinese=False):
    """The precondition that sets the schedule, stated whenever animal work is in the plan."""
    if chinese:
        return {
            "precondition": "动物实验必须先获得机构动物伦理委员会（IACUC 或同等机构）批准才能开始，"
                            "这不是可以并行推进的一项，而是整段动物工作的前置条件。",
            "why_it_sets_the_schedule": "伦理委员会通常按月开会审议，从提交到批准普遍需要数周到数月；"
                                        "剂量、动物数、给药途径或终点的任何改动都需要重新审议或提交修正案。"
                                        "所以这些数字要在申请之前定下来，而不是在实验中途调整。",
            "same_numbers": "申请表要求填写的物种、剂量、每组动物数和给药次数，"
                            "正是决定需要多少毫克肽的那四个数——所以用量在写申请的同一时刻就能算出来。",
            "not_a_legal_opinion": "这是流程上的前置关系，不是对你所在机构具体规程或所在地法规的解释；"
                                   "具体周期和材料要求以你机构动物管理委员会的规定为准。",
        }
    return {
        "precondition": "Animal work cannot begin until an institutional animal ethics committee "
                        "(IACUC or equivalent) approves the protocol. This is not a parallel track; "
                        "it gates the whole in-vivo segment.",
        "why_it_sets_the_schedule": "Committees typically meet monthly and approval commonly takes "
                                    "weeks to months. Changing the dose, the group size, the route or "
                                    "the endpoint requires a new review or an amendment, so those "
                                    "numbers are fixed before submission, not adjusted mid-study.",
        "same_numbers": "The application asks for species, dose, animals per group and dosing "
                        "schedule -- exactly the four numbers that determine the milligrams of "
                        "peptide needed. The quantity is computable when the application is written.",
        "not_a_legal_opinion": "This is a procedural precondition, not an interpretation of your "
                               "institution's rules or your jurisdiction's regulations. Your animal "
                               "care committee sets the actual timeline and required documents.",
    }


def material_for_the_plan(*, isolates=1, replicates=3, top_ug_per_ml=256.0, in_vivo=False,
                          dose_mg_per_kg=None, animal_mass_kg=MOUSE_MASS_KG, animals_per_group=8,
                          peptide_groups=2, doses_per_animal=3, isolated_yield=SPPS_ISOLATED_YIELD,
                          chinese=False):
    """Milligrams the stated plan consumes, and the synthesis scale that implies.

    Every figure is a multiplication over a stated volume or dose, so each one can be checked by
    hand. The in-vivo half is computed only when a dose is given: a plan that has not chosen a
    dose has not yet reached the point where its material requirement exists, and inventing a
    dose to fill the gap would be the dishonest way to produce a number.
    """
    per_series_mg = top_ug_per_ml * WELL_VOLUME_ML * SERIES_FACTOR * DEAD_VOLUME_FACTOR / 1000.0
    in_vitro_mg = per_series_mg * max(int(isolates), 0) * max(int(replicates), 0)
    # Three decimals, not two: a single MIC series is about 0.15 mg, and rounding a
    # sub-milligram figure to 0.15 loses the arithmetic a reader would check by hand.
    result = {"in_vitro_mg": round(in_vitro_mg, 3),
              "in_vitro_basis": ("MIC 系列每株每重复约 " + str(round(per_series_mg, 3)) + " mg（顶孔 "
                                 + str(top_ug_per_ml) + " ug/mL，100 uL/孔，含稀释与死体积）"
                                 if chinese else
                                 str(round(per_series_mg, 3)) + " mg per isolate per replicate at a "
                                 + str(top_ug_per_ml) + " ug/mL top well, 100 uL wells, dilution series "
                                 "and dead volume included")}
    in_vivo_mg = 0.0
    if in_vivo:
        if not isinstance(dose_mg_per_kg, (int, float)) or dose_mg_per_kg <= 0:
            result["in_vivo_not_computed"] = (
                "动物实验用量取决于剂量（mg/kg）、动物体重、每组只数和给药次数。这个方案还没有定剂量，"
                "所以用量还不存在——而伦理申请也要填这个数，两件事在同一步。"
                if chinese else
                "The in-vivo requirement depends on the dose in mg/kg, the animal mass, the group "
                "size and the number of doses. This plan has not chosen a dose, so the requirement "
                "does not exist yet -- and the ethics application asks for that same number.")
        else:
            per_dose_mg = float(dose_mg_per_kg) * float(animal_mass_kg)
            in_vivo_mg = (per_dose_mg * max(int(animals_per_group), 0) * max(int(peptide_groups), 0)
                          * max(int(doses_per_animal), 0) * 1.3)
            result.update(in_vivo_mg=round(in_vivo_mg, 2),
                          mg_per_animal_per_dose=round(per_dose_mg, 3),
                          in_vivo_basis=(str(dose_mg_per_kg) + " mg/kg x " + str(animal_mass_kg)
                                         + " kg x " + str(animals_per_group) + " 只/组 x "
                                         + str(peptide_groups) + " 个给药组 x " + str(doses_per_animal)
                                         + " 次给药，配药死体积按 1.3 倍计"
                                         if chinese else
                                         str(dose_mg_per_kg) + " mg/kg x " + str(animal_mass_kg)
                                         + " kg x " + str(animals_per_group) + " animals x "
                                         + str(peptide_groups) + " dosed groups x "
                                         + str(doses_per_animal) + " doses, with a 1.3x dosing "
                                         "dead-volume allowance"))
        result["approval"] = approval_precedes_animal_work(chinese)
    purified_mg = in_vitro_mg + in_vivo_mg
    yield_fraction = float(isolated_yield) if isolated_yield and isolated_yield > 0 else SPPS_ISOLATED_YIELD
    scale_mg = purified_mg / yield_fraction if purified_mg else 0.0
    low = purified_mg / ISOLATED_YIELD_RANGE[1] if purified_mg else 0.0
    high = purified_mg / ISOLATED_YIELD_RANGE[0] if purified_mg else 0.0
    result.update(purified_mg=round(purified_mg, 2), synthesis_scale_mg=round(scale_mg, 1),
                  synthesis_scale_range_mg=[round(low, 1), round(high, 1)],
                  isolated_yield_used=yield_fraction)
    # Which constraint actually binds. Saying "material" when a single standard synthesis run
    # covers the whole plan would be false caution; saying nothing when the plan needs gram
    # quantities hides the one number that changes the production route.
    if scale_mg >= GRAM_SCALE_MG:
        result["binding_constraint"] = "material"
        result["reading"] = (
            "这个方案需要纯肽约 " + str(round(purified_mg, 1)) + " mg，按 "
            + str(round(yield_fraction * 100)) + "% 纯化收率要在约 " + str(round(scale_mg)) +
            " mg 规模上合成——已经到了克级，会改变制备路线的取舍（固相合成成本随规模线性上升，"
            "表达路线在这个量级才开始有意义）。这是设备之外的真实约束。"
            if chinese else
            "This plan needs about " + str(round(purified_mg, 1)) + " mg of purified peptide, which "
            "at " + str(round(yield_fraction * 100)) + "% isolated yield means synthesising at roughly "
            + str(round(scale_mg)) + " mg. That is gram scale, and it changes the production-route "
            "trade-off: solid-phase cost rises with scale, and expression only starts to make sense "
            "here. This is a real constraint that equipment does not remove.")
    elif in_vivo:
        result["binding_constraint"] = "approval"
        result["reading"] = (
            "纯肽约 " + str(round(purified_mg, 1)) + " mg，合成规模约 " + str(round(scale_mg)) +
            " mg——一次标准固相合成就能覆盖，用量不是这个方案的瓶颈。设定日程的是伦理审批："
            "它必须在动物实验之前完成，且剂量和动物数一旦改动就要重新审议。"
            if chinese else
            "About " + str(round(purified_mg, 1)) + " mg purified, a synthesis scale near "
            + str(round(scale_mg)) + " mg -- one standard solid-phase run covers the plan, so material "
            "is not this plan's bottleneck. Ethics approval sets the schedule: it precedes the animal "
            "work, and changing the dose or group size sends the protocol back for review.")
    else:
        result["binding_constraint"] = "neither_yet"
    result["what_this_does_not_say"] = (
        "这些是消耗量的乘法，不是报价，也不保证收率。难合成的序列（长、易聚集、需要二硫键折叠）"
        "收率会低于所用假设；实际用量还要加上摸索条件、失败重做和留样。"
        if chinese else
        "These are consumption multiplications, not a quotation, and the yield is not guaranteed. A "
        "difficult sequence -- long, aggregation-prone, or needing disulfide folding -- lands below "
        "the assumed yield, and real use adds method development, repeats and retained samples.")
    return result


# The researcher's own words, never the model's: the same rule the rest of the scope detection
# follows. A plan reaches animal work because the person asking said so, and a model that wrote
# "动物实验" into a section heading it invented is not evidence of scope.
IN_VIVO_WORDS = re.compile(
    r"动物实验|动物房|动物模型|感染模型|小鼠|大鼠|兔|体内实验|体内疗效|活体|"
    r"\bin\s?vivo\b|\bmurine\b|\bmice\b|\bmouse\b|\brats?\b|\banimal (?:study|studies|work|model|experiment)",
    re.IGNORECASE)
# "不做动物实验" states that animal work is out of scope, which is also the researcher deciding.
_NEGATED = re.compile(r"(?:不(?:做|用|考虑|涉及)|无需|暂不|没有|不打算|排除)\s*$"
                      r"|\b(?:no|not|without|exclude|excluding|avoid)\b[^.!?;\n]{0,65}$", re.I)


def in_vivo_asked_for(text):
    """Did the researcher put animal work in scope? Returns their own phrase, or ''."""
    raw = str(text or "")
    for found in IN_VIVO_WORDS.finditer(raw):
        if _NEGATED.search(raw[max(0, found.start() - 80):found.start()]):
            continue
        return found.group(0)
    return ""
