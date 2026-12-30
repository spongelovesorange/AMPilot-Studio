"""What each candidate is exposed to in the matrix it has to work in.

The review this replaces returned a category per axis -- `release_fit =
"surface_retention_or_release_must_be_defined"` -- which restates the question it
was asked. Worse, three of its six axes were derived from the application context
alone, so every candidate in a batch received the same card and the comparison the
step exists for could not be made.

An axis here carries four things instead of a label: which direction this
candidate sits in and the number that puts it there, the matrix condition that
makes it matter, what can be done about it, and the one experiment that would
settle it. None of it is prediction. There is no validated model from sequence to
retained activity in a formulation, and this does not pretend to be one: it is the
triage a formulation-aware colleague does before any data exists, which is to
enumerate the ways this will fail and design the assay that tells them apart.

The axis set is not invented here. A 2026 translational review of why AMPs stall
asks for exactly this, early: "Serum, physiological salt, and relevant biological
matrices should be introduced early to identify protein binding or ionic loss of
activity, together with protease-stability testing", inside a decision matrix of
mechanism, microbial susceptibility, host response, formulation, safety and
disease-relevant efficacy. Introducing those matrices early is the whole cost
argument: the cheapest experiment is the one that stops a route before a month
goes into it.

Three things follow from that and are load-bearing:

Direction is reliable, magnitude is not. Charge density predicts *that* a cationic
peptide is more exposed to anionic protein, not *how much* activity it loses, so
every verdict is comparative and no absolute threshold is invented. The one
exception is `aggregation`, where this codebase already has its own watch line.

Ranking is within the batch and says so. "Lowest exposure of these three" is a
defensible statement; "low exposure" is not.

The strongest statements are not about the candidate at all. A ~100-fold activity
cost on immobilization applies to every peptide equally, and it is the most
reliable line on the card. It is marked as applying to all rather than dressed up
as a per-candidate finding.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .matrices import MatrixProfile, Preservative

# Descriptor names as the saved candidate profile stores them. Read rather than
# recomputed: the profile beside this already carries 46 metrics per candidate,
# including the Boman binding proxy whose own note says high values suggest
# serum-protein binding, and the old review ignored all of them to recompute a
# hydrophobic fraction from a residue set.
NET_CHARGE = "net_charge"
CHARGE_DENSITY = "charge_density"
GRAVY = "gravy_kyte_doolittle"
HYDROPHOBIC_FRACTION = "hydrophobic_fraction"
BOMAN = "boman_index"
AGGREGATION = "aggregation_descriptor"
SOLUBILITY = "solubility_descriptor"
LENGTH = "length"
PROTEASE_SITES = {
    "trypsin_like": "trypsin_like_sites",
    "elastase_like": "elastase_like_sites",
    "chymotrypsin_like": "chymotrypsin_like_sites",
}

# This codebase raises `aggregation_watch` here (sequence_utils), and the
# hemolysis study that ordered the candidate card puts aggregation propensity
# first among its variables. It is the only absolute line used anywhere below.
AGGREGATION_WATCH = 0.72


@dataclass(frozen=True)
class AxisFinding:
    """One way this candidate could fail in this matrix."""

    axis: str
    title_en: str
    title_zh: str
    # "elevated" | "moderate" | "lower" | "applies_to_all" | "not_enough_data"
    verdict: str
    # The candidate's own numbers that put it there. Empty when applies_to_all.
    driver_en: str
    driver_zh: str
    # The measured matrix condition that makes this axis matter here.
    why_here_en: str
    why_here_zh: str
    what_to_do_en: str
    what_to_do_zh: str
    how_to_test_en: str
    how_to_test_zh: str
    # A sentence stating this finding with its qualification already attached.
    # The model writes prose from this payload, and given a bare verdict of
    # "lower" it wrote "更低的屏蔽/吸附负担" -- a rank turned into a property --
    # which the pre-publication check correctly refused. Supplying the sentence
    # is the same move the reviewer makes when it supplies a replacement.
    statement_en: str = ""
    statement_zh: str = ""
    # Which saved descriptors this reads, so no number on the card is unsourced.
    basis: List[str] = field(default_factory=list)
    reference: str = ""
    applies_to_all: bool = False
    # Position within this batch on this axis, 1 = least exposed. None when the
    # axis does not separate candidates.
    rank_in_batch: Optional[int] = None
    batch_size: int = 0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "axis": self.axis, "title_en": self.title_en, "title_zh": self.title_zh,
            "verdict": self.verdict,
            "driver_en": self.driver_en, "driver_zh": self.driver_zh,
            "why_here_en": self.why_here_en, "why_here_zh": self.why_here_zh,
            "statement_en": self.statement_en, "statement_zh": self.statement_zh,
            "what_to_do_en": self.what_to_do_en, "what_to_do_zh": self.what_to_do_zh,
            "how_to_test_en": self.how_to_test_en, "how_to_test_zh": self.how_to_test_zh,
            "basis": self.basis, "reference": self.reference,
            "applies_to_all": self.applies_to_all,
            "rank_in_batch": self.rank_in_batch, "batch_size": self.batch_size,
        }


@dataclass
class CandidateExposure:
    candidate_id: str
    matrix_key: str
    matrix_name_en: str
    matrix_name_zh: str
    findings: List[AxisFinding] = field(default_factory=list)
    missing_descriptors: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "candidate_id": self.candidate_id, "matrix_key": self.matrix_key,
            "matrix_name_en": self.matrix_name_en, "matrix_name_zh": self.matrix_name_zh,
            "findings": [finding.as_dict() for finding in self.findings],
            "missing_descriptors": self.missing_descriptors,
        }


def _value(descriptors: Mapping[str, Any], name: str) -> Optional[float]:
    raw = descriptors.get(name)
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _num(value: Optional[float], digits: int = 2) -> str:
    """Trim trailing decimal zeros only -- 140 mM must not print as 14."""
    if value is None:
        return "—"
    text = f"{value:.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _ranked(values: Mapping[str, Optional[float]], higher_is_worse: bool = True) -> Dict[str, Optional[int]]:
    """Position within the batch, 1 = least exposed. Ties share a position."""
    present = {cid: value for cid, value in values.items() if value is not None}
    if len(present) < 2:
        return {cid: None for cid in values}
    order = sorted(set(present.values()), reverse=not higher_is_worse)
    position = {value: index + 1 for index, value in enumerate(order)}
    return {cid: position.get(value) if value is not None else None for cid, value in values.items()}


def _verdict(rank: Optional[int], size: int) -> str:
    if rank is None or size < 2:
        return "not_enough_data"
    if rank == 1:
        return "lower"
    if rank >= size:
        return "elevated"
    return "moderate"


# --- the axes ---------------------------------------------------------------
#
# Each builder receives the candidate's descriptors, the matrix, and the ranking
# already computed across the batch on that axis's driver. A builder returns None
# when the axis has nothing to say here, so a card never carries a row that exists
# only to be filled with "not assessed".


def _driver_of(axis: str, descriptors: Mapping[str, Any], matrix: MatrixProfile) -> Optional[float]:
    """The single number this axis ranks candidates on."""
    if axis in {"anionic_protein_masking", "matrix_charge_complexation"}:
        return _value(descriptors, CHARGE_DENSITY) or _value(descriptors, NET_CHARGE)
    if axis == "protein_binding":
        return _value(descriptors, BOMAN)
    if axis in {"ionic_strength", "divalent_cations"}:
        return _value(descriptors, NET_CHARGE)
    if axis == "proteolysis":
        total = 0.0
        found = False
        for family in matrix.protease_families:
            sites = _value(descriptors, PROTEASE_SITES.get(family, ""))
            if sites is not None:
                total += sites
                found = True
        return total if found else None
    if axis == "container_adsorption":
        charge = _value(descriptors, NET_CHARGE)
        gravy = _value(descriptors, GRAVY)
        if charge is None and gravy is None:
            return None
        return (charge or 0.0) + max(gravy or 0.0, 0.0)
    if axis == "aggregation":
        return _value(descriptors, AGGREGATION)
    if axis == "lipid_partitioning":
        # Into fat, not onto protein: hydrophobicity is what moves a peptide into a
        # lipid phase, so GRAVY leads and the hydrophobic fraction fills in for it.
        gravy = _value(descriptors, GRAVY)
        return gravy if gravy is not None else _value(descriptors, HYDROPHOBIC_FRACTION)
    return None


def _finding(axis: str, descriptors: Mapping[str, Any], matrix: MatrixProfile,
             rank: Optional[int], size: int,
             preservative: Optional["Preservative"] = None) -> Optional[AxisFinding]:
    charge = _value(descriptors, NET_CHARGE)
    density = _value(descriptors, CHARGE_DENSITY)
    gravy = _value(descriptors, GRAVY)
    boman = _value(descriptors, BOMAN)
    aggregation = _value(descriptors, AGGREGATION)
    verdict = _verdict(rank, size)
    common = {"rank_in_batch": rank, "batch_size": size}

    if axis == "anionic_protein_masking":
        if density is None and charge is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Masking by anionic protein", title_zh="阴离子蛋白屏蔽",
            verdict=verdict,
            driver_en=f"net charge {_num(charge)}, charge density {_num(density)} per residue",
            driver_zh=f"净电荷 {_num(charge)}，电荷密度 {_num(density)}/残基",
            why_here_en=(f"{matrix.name_en} carries about {_num(matrix.protein_mg_per_ml, 1)} mg/mL protein. "
                         "Lipocalin is the predominant anionic protein in tears and is the proposed reason a "
                         "covalently attached cationic Mel4 coating loses activity over nights of wear, so the "
                         "more cationic the peptide, the more of that protein it collects."
                         if matrix.key == "tear_film" else
                         f"{matrix.name_en} carries about {_num(matrix.protein_mg_per_ml, 1)} mg/mL protein, and "
                         "anionic components of it bind a cationic peptide before its target does."),
            why_here_zh=(f"{matrix.name_zh}中蛋白约 {_num(matrix.protein_mg_per_ml, 1)} mg/mL。"
                         "脂质运载蛋白是泪液里含量最高的阴离子蛋白，也是文献提出的共价 Mel4 涂层多晚佩戴后失活的原因；"
                         "肽越阳离子，吸附上去的这类蛋白越多。"
                         if matrix.key == "tear_film" else
                         f"{matrix.name_zh}中蛋白约 {_num(matrix.protein_mg_per_ml, 1)} mg/mL，"
                         "其中的阴离子组分会先于目标菌结合阳离子肽。"),
            what_to_do_en=("Do not read a clean-surface result as a use result. Pre-soak in the actual matrix before "
                           "measuring, and keep a lower-charge candidate in the comparison so masking and intrinsic "
                           "potency can be separated."),
            what_to_do_zh=("不要把洁净表面上的结果当成使用结果。测之前先用真实基质浸泡，并在对比里保留一条低电荷候选，"
                           "这样才能把屏蔽和本身活性分开。"),
            how_to_test_en=("Measure activity and surface-retained peptide together after 0/8/24 h in the matrix. Both "
                            "falling means the peptide is coming off; activity falling while retained peptide holds "
                            "means it is being masked."),
            how_to_test_zh=("在基质中 0/8/24 h 后同时测活性与表面残留肽量。两者都掉是脱落；活性掉而残留量不变是被屏蔽。"),
            basis=[NET_CHARGE, CHARGE_DENSITY],
            reference="Effect of Deposition and Protease Digestion on AMP-Coated Contact Lenses, PMC9863661",
            **common)

    if axis == "protein_binding":
        if boman is None and gravy is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Binding to matrix protein", title_zh="基质蛋白结合",
            verdict=verdict,
            driver_en=f"Boman index {_num(boman)} kcal/mol, GRAVY {_num(gravy)}",
            driver_zh=f"Boman 指数 {_num(boman)} kcal/mol，GRAVY {_num(gravy)}",
            why_here_en=(f"{matrix.name_en} carries roughly {_num(matrix.protein_mg_per_ml, 0)} mg/mL protein, "
                         "mostly albumin. A peptide bound to albumin is not available to the target."),
            why_here_zh=(f"{matrix.name_zh}中蛋白约 {_num(matrix.protein_mg_per_ml, 0)} mg/mL，以白蛋白为主。"
                         "结合在白蛋白上的肽对目标菌是不可用的。"),
            what_to_do_en=("Assay in the protein load the peptide will actually meet rather than in broth alone; a "
                           "potency measured without protein is an upper bound, not a working number."),
            what_to_do_zh=("在肽真正会遇到的蛋白负荷下做实验，而不是只用培养基；无蛋白条件下测到的活性是上限，不是实际值。"),
            how_to_test_en="Run the MIC with and without 10-50% serum, or with 3-4% albumin, and compare the shift.",
            how_to_test_zh="在有/无 10–50% 血清（或 3–4% 白蛋白）下各测一次 MIC，比较位移。",
            basis=[BOMAN, GRAVY],
            reference="Boman index; serum-protein binding is a documented AMP failure mode",
            **common)

    if axis == "ionic_strength":
        if charge is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Ionic strength", title_zh="离子强度",
            verdict=verdict,
            driver_en=f"net charge {_num(charge)} — the more the kill depends on electrostatics, the more salt screens it",
            driver_zh=f"净电荷 {_num(charge)}——杀菌越依赖静电，盐屏蔽的影响越大",
            why_here_en=f"{matrix.name_en} sits at about {_num(matrix.monovalent_mM, 0)} mM monovalent salt.",
            why_here_zh=f"{matrix.name_zh}的一价盐约 {_num(matrix.monovalent_mM, 0)} mM。",
            what_to_do_en=("Salt sensitivity is peptide-specific within a family -- hBD1 and hBD2 are inactivated at "
                           "physiological salt while hBD3 is not -- so measure it rather than assuming it."),
            what_to_do_zh=("同一家族内盐敏感性差别很大——hBD1/hBD2 在生理盐浓度下失活而 hBD3 不受影响——"
                           "所以要测，不要假设。"),
            how_to_test_en="MIC in low-salt broth against MIC at the matrix's salt concentration, same plate.",
            how_to_test_zh="同一块板上，低盐培养基 MIC 与基质盐浓度下的 MIC 对比。",
            basis=[NET_CHARGE],
            reference="Salt-resistant alpha-helical cationic AMPs, AAC; hBD1/2 vs hBD3 salt sensitivity",
            **common)

    if axis == "divalent_cations":
        if charge is None or matrix.divalent_mM is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Divalent cations", title_zh="二价阳离子",
            verdict=verdict,
            driver_en=f"net charge {_num(charge)} competing for LPS phosphate sites",
            driver_zh=f"净电荷 {_num(charge)}，与二价阳离子竞争 LPS 磷酸位点",
            why_here_en=(f"{matrix.name_en} carries about {_num(matrix.divalent_mM, 2)} mM Ca/Mg. For scale, 5 mM "
                         "Mg raised MIC up to 16-fold in one study, so this matrix is well below the concentration "
                         "where that effect was measured."
                         if (matrix.divalent_mM or 0) < 1 else
                         f"{matrix.name_en} carries about {_num(matrix.divalent_mM, 2)} mM Ca/Mg, within the range "
                         "where cation antagonism is measurable: 5 mM Mg raised MIC up to 16-fold in one study."),
            why_here_zh=(f"{matrix.name_zh}的 Ca/Mg 约 {_num(matrix.divalent_mM, 2)} mM。作为参照，有研究在 5 mM Mg²⁺ 下"
                         "观察到 MIC 上升最多 16 倍——这个基质远低于那个浓度，所以这一条在这里是次要的。"
                         if (matrix.divalent_mM or 0) < 1 else
                         f"{matrix.name_zh}的 Ca/Mg 约 {_num(matrix.divalent_mM, 2)} mM，已进入可观察到拮抗的范围："
                         "有研究在 5 mM Mg²⁺ 下 MIC 上升最多 16 倍。"),
            what_to_do_en=("Add Ca/Mg at the matrix concentration to the assay rather than testing in cation-free "
                           "broth, which flatters an electrostatically driven peptide."),
            what_to_do_zh=("在实验里按基质浓度加 Ca/Mg，不要用无二价阳离子的培养基——那会高估静电驱动的肽。"),
            how_to_test_en="MIC with and without 1-2 mM Ca/Mg added, same inoculum and medium.",
            how_to_test_zh="同一接种量和培养基下，加/不加 1–2 mM Ca/Mg 各测一次 MIC。",
            basis=[NET_CHARGE],
            reference="Additivity and synergy between an antimicrobial peptide and inhibitory ions, BBA 2014",
            **common)

    if axis == "proteolysis":
        families = [family for family in matrix.protease_families if PROTEASE_SITES.get(family)]
        if not families:
            return None
        counts = {family: _value(descriptors, PROTEASE_SITES[family]) for family in families}
        if all(count is None for count in counts.values()):
            return None
        detail_en = ", ".join(f"{family.replace('_', ' ')} {_num(count, 0)}" for family, count in counts.items())
        detail_zh = ", ".join(f"{family.replace('_', ' ')} {_num(count, 0)}" for family, count in counts.items())
        return AxisFinding(
            axis=axis, title_en="Proteolysis", title_zh="蛋白酶降解",
            verdict=verdict,
            driver_en=f"cleavage sites for the proteases present here: {detail_en}",
            driver_zh=f"本基质相关蛋白酶的切割位点：{detail_zh}",
            why_here_en=(f"{matrix.name_en} is dominated by {', '.join(f.replace('_', ' ') for f in families)}. "
                         "Which protease family matters is a property of the matrix, not of the peptide."),
            why_here_zh=(f"{matrix.name_zh}以 {', '.join(f.replace('_', ' ') for f in families)} 为主。"
                         "哪一类蛋白酶重要由基质决定，不由肽决定。"),
            what_to_do_en=("If the site count is the limiting factor, the established routes are D-amino acid "
                           "substitution, cyclisation, terminal capping or PEGylation -- each of which changes the "
                           "molecule, so decide before synthesis rather than after."),
            what_to_do_zh=("如果位点数是限制因素，常用路线是 D-型氨基酸替换、环化、末端封端或 PEG 化——"
                           "每一种都会改变分子本身，所以要在合成之前决定，不是之后。"),
            how_to_test_en=("Incubate in the matrix and assay activity at 0/2/8/24 h; a parallel intact-peptide readout "
                            "separates degradation from binding."),
            how_to_test_zh=("在基质中孵育并于 0/2/8/24 h 测活性；同时测完整肽量，可以把降解和结合分开。"),
            basis=[PROTEASE_SITES[family] for family in families],
            reference="Matrix-specific protease panels; neutrophil elastase dominates inflamed tissue",
            **common)

    if axis == "container_adsorption":
        if charge is None and gravy is None:
            return None
        protein_free = (matrix.protein_mg_per_ml or 0.0) < 1.0
        return AxisFinding(
            axis=axis, title_en="Loss to container and labware", title_zh="器皿吸附损失",
            verdict=verdict,
            driver_en=f"net charge {_num(charge)}, GRAVY {_num(gravy)}",
            driver_zh=f"净电荷 {_num(charge)}，GRAVY {_num(gravy)}",
            why_here_en=("At typical assay concentrations 90% or more of a cationic peptide can adsorb to glass or "
                         "polypropylene walls. " + ("This matrix has little or no protein to block it, which is "
                         "where the loss is worst and where it is most easily misread as low potency."
                         if protein_free else "Matrix protein competes for the surface and reduces, but does not "
                         "remove, the loss.")),
            why_here_zh=("在常用实验浓度下，阳离子肽有 90% 以上可能吸附到玻璃或聚丙烯管壁上。"
                         + ("这个基质几乎没有蛋白来阻挡，损失在这里最严重，也最容易被误读成活性差。"
                            if protein_free else "基质蛋白会竞争表面，能减轻但不能消除这种损失。")),
            what_to_do_en=("Low-binding tubes and tips, and 0.002% polysorbate-80 or 3-4% albumin in the assay. This is "
                           "a handling decision, not a property of the peptide, and it changes the number you measure."),
            what_to_do_zh=("用低吸附管和枪头，实验里加 0.002% 吐温-80 或 3–4% 白蛋白。这是操作层面的决定，"
                           "不是肽的性质，但它会改变你测到的数字。"),
            how_to_test_en=("Quantify the peptide actually in solution after the transfers the assay uses, before "
                            "attributing a high MIC to the peptide."),
            how_to_test_zh=("在把高 MIC 归因于肽之前，先按实验的实际转移步骤测一次溶液里真正剩下多少肽。"),
            basis=[NET_CHARGE, GRAVY],
            reference="Adsorption of Cationic Peptides to Solid Surfaces of Glass and Plastic, PLoS ONE 2015",
            **common)

    if axis == "lipid_partitioning":
        hydrophobic = _value(descriptors, HYDROPHOBIC_FRACTION)
        if gravy is None and hydrophobic is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Partitioning into the fat phase", title_zh="进入脂肪相",
            verdict=verdict,
            driver_en=f"GRAVY {_num(gravy)}, hydrophobic fraction {_num(hydrophobic)}",
            driver_zh=f"GRAVY {_num(gravy)}，疏水分数 {_num(hydrophobic)}",
            why_here_en=("A fat phase takes peptide out of the water where the bacteria are, and it is not a small "
                         "effect: nisin at 50 U/mL lost about 33% of its activity in skim milk, about 50% at 1.29% "
                         "fat and more than 88% at 12.9% fat, and homogenising the milk made it worse by increasing "
                         "the fat surface available to adsorb it."),
            why_here_zh=("脂肪相会把肽从细菌所在的水相里拿走，而且量级不小：尼生素 50 U/mL 在脱脂奶里损失约 33%，"
                         "在 1.29% 脂肪里约 50%，在 12.9% 脂肪里超过 88%；均质化增加脂肪表面积后损失更大。"),
            what_to_do_en=("Measure in the actual fat content you will use, not in buffer, and run a defatted or "
                           "skim arm beside it so the loss can be attributed."),
            what_to_do_zh="在你真正要用的脂肪含量里测，不要在缓冲液里测；并行做一个脱脂/低脂组，才能把损失归因。",
            how_to_test_en=("Same peptide and inoculum in buffer, in the skim or defatted matrix and in the whole "
                            "matrix; compare the concentration needed for the same kill."),
            how_to_test_zh="同一批肽、同一接种量，在缓冲液、脱脂基质和全脂基质里并行；比较达到同样杀菌所需的浓度。",
            basis=[GRAVY, HYDROPHOBIC_FRACTION],
            reference=("Influence of fat and emulsifiers on the efficacy of nisin in inhibiting Listeria "
                       "monocytogenes in fluid milk, J Dairy Sci 1992"),
            **common)

    if axis == "aggregation":
        if aggregation is None:
            return None
        over_watch = aggregation >= AGGREGATION_WATCH
        return AxisFinding(
            axis=axis, title_en="Aggregation and solubility", title_zh="聚集与溶解",
            verdict="elevated" if over_watch else verdict,
            driver_en=(f"aggregation proxy {_num(aggregation)}"
                       + (f" — at or above this codebase's {AGGREGATION_WATCH} watch line" if over_watch else "")
                       + f", GRAVY {_num(gravy)}"),
            driver_zh=(f"聚集倾向 {_num(aggregation)}"
                       + (f"——达到本代码 {AGGREGATION_WATCH} 的关注线" if over_watch else "")
                       + f"，GRAVY {_num(gravy)}"),
            why_here_en="A peptide that cannot be brought into solution at the formulation concentration has no other axis.",
            why_here_zh="如果在制剂浓度下配不成溶液，后面所有轴都不用谈了。",
            what_to_do_en=("Establish the concentration ceiling in the intended vehicle before designing anything "
                           "downstream of it."),
            what_to_do_zh="在设计下游任何东西之前，先确定它在目标介质里的浓度上限。",
            how_to_test_en="Prepare at the intended concentration, centrifuge, and quantify what stayed in solution.",
            how_to_test_zh="按目标浓度配制后离心，测上清里还剩多少。",
            basis=[AGGREGATION, GRAVY, SOLUBILITY],
            reference="Heuristic aggregation proxy; the hemolysis study ranks aggregation propensity first",
            **common)

    if axis == "matrix_charge_complexation":
        if density is None and charge is None:
            return None
        return AxisFinding(
            axis=axis, title_en="Charge complexation with the matrix", title_zh="与基质的电荷复合",
            verdict=verdict,
            driver_en=f"charge density {_num(density)} per residue, net charge {_num(charge)}",
            driver_zh=f"电荷密度 {_num(density)}/残基，净电荷 {_num(charge)}",
            why_here_en=("Alginate, hyaluronic acid, carbomer and CMC are all anionic, so a cationic peptide forms a "
                         "polyelectrolyte complex with the matrix itself. That can quench activity or be used "
                         "deliberately for sustained release -- which of the two depends on the release this "
                         "formulation wants."),
            why_here_zh=("海藻酸、透明质酸、卡波姆、CMC 都带负电，阳离子肽会与基质本身形成聚电解质复合物。"
                         "这既可能把活性压住，也可以被有意用来做缓释——是哪一种取决于这个制剂想要的释放方式。"),
            what_to_do_en=("Decide the intended release first. If immediate activity is wanted, a neutral matrix (PEG, "
                           "poloxamer) avoids the complex; if sustained release is wanted, the complex is the mechanism."),
            what_to_do_zh=("先定想要的释放方式。要即时活性就换中性基质（PEG、泊洛沙姆）避开复合；"
                           "要缓释，这个复合本身就是机制。"),
            how_to_test_en=("Compare release and activity from the anionic matrix against a neutral one at the same "
                            "loading."),
            how_to_test_zh="同一载量下，比较阴离子基质与中性基质的释放和活性。",
            basis=[CHARGE_DENSITY, NET_CHARGE],
            reference="Complexation between antimicrobial peptides and polyelectrolytes, Adv Colloid Interface Sci 2019",
            **common)

    if axis == "oxidative_damage":
        return AxisFinding(
            axis=axis, title_en="An oxidising preservative is already in this formulation",
            title_zh="这个配方里的防腐剂是氧化性的",
            verdict="applies_to_all",
            driver_en="", driver_zh="",
            why_here_en=(f"{preservative.name_en if preservative else 'The preservative here'} works by oxidation, "
                         "not by charge, so the competition a second polycation would face does not apply. What "
                         "does apply is the peptide's own oxidisable residues: Met, Cys and Trp are modified by "
                         "peroxide, which changes the molecule rather than merely competing with it."),
            why_here_zh=(f"{preservative.name_zh if preservative else '这里的防腐剂'}靠氧化起作用，不是靠电荷，"
                         "所以第二个聚阳离子的竞争问题在这里不存在。真正的问题是肽自身的可氧化残基："
                         "Met、Cys、Trp 会被过氧化物修饰——那是把分子改掉，不只是和它竞争。"),
            what_to_do_en=("Count the Met, Cys and Trp in each candidate before anything else; a peptide with none "
                           "of them is a very different proposition here from one with several."),
            what_to_do_zh=("先数每条候选里的 Met、Cys、Trp；一条都没有的肽在这里和有好几个的完全是两回事。"),
            how_to_test_en=("Incubate in the preservative system and look for the mass shifts of oxidation by "
                            "LC-MS, alongside activity."),
            how_to_test_zh="在防腐体系中孵育，用 LC-MS 看氧化对应的质量位移，同时测活性。",
            basis=[], reference="Oxidising ophthalmic preservative systems; Met/Cys/Trp oxidation",
            applies_to_all=True, rank_in_batch=None, batch_size=size)

    if axis == "polycation_redundancy":
        named_en = preservative.name_en if preservative else "PHMB or polyquaternium-1"
        named_zh = preservative.name_zh if preservative else "PHMB 或 polyquaternium-1"
        detail_en = (" " + preservative.note_en) if preservative else ""
        detail_zh = ("" + preservative.note_zh) if preservative else ""
        # The question the agent failed to ask on its own: a live run proposed
        # adding a cationic peptide to a PHMB solution and never asked what the
        # peptide adds that the polycation already there does not. It is a
        # property of the matrix, equal for every candidate, and it decides
        # whether the project is worth running at all.
        return AxisFinding(
            axis=axis, title_en="A polycation is already in this formulation",
            title_zh="这个配方里已经有一个聚阳离子了",
            verdict="applies_to_all",
            driver_en="", driver_zh="",
            why_here_en=(f"{named_en} is a cationic membrane-active biocide, so a cationic peptide added here is a "
                         f"second polycation competing for the same anionic sites.{detail_en} The differentiating "
                         "question is whether the peptide covers something the preservative does not -- these "
                         "agents are reported effective against bacteria, minimally against fungi and not against "
                         "Acanthamoeba."),
            why_here_zh=(f"{named_zh}是阳离子膜活性杀菌剂，所以在这里加一条阳离子肽，等于让第二个聚阳离子去竞争"
                         f"同一批阴离子位点。{detail_zh}真正的差异化问题是：这条肽能不能覆盖防腐剂覆盖不了的东西"
                         "——这类药剂被报道对细菌有效、对真菌效果有限、对棘阿米巴无效。"),
            what_to_do_en=("Answer the necessity question before the compatibility one. If the peptide only "
                           "repeats what the preservative already does, compatibility work is spent on a feature "
                           "the product has. State the intended gap -- spectrum, resistance, a lower preservative "
                           "load -- and design the comparison around it."),
            what_to_do_zh=("先回答必要性，再谈相容性。如果这条肽只是重复防腐剂已经在做的事，相容性实验就是为一个"
                           "产品已有的功能买单。先说清楚想补的缺口是什么——谱、耐药、还是降低防腐剂用量——"
                           "再围绕它设计对比。"),
            how_to_test_en=("Run the peptide against the preservative alone and against the combination, on the "
                            "organism the gap is claimed for. Additivity or antagonism between the two "
                            "polycations is the readout, not the peptide's own MIC."),
            how_to_test_zh=("在声称有缺口的那个菌上，比较单用防腐剂、单用肽、两者合用。读数是两个聚阳离子之间"
                            "的加成还是拮抗，不是这条肽自己的 MIC。"),
            basis=[],
            reference="Common Ophthalmic Preservatives in Soft Contact Lens Care Products, PMID 34522149",
            applies_to_all=True, rank_in_batch=None, batch_size=size)

    if axis == "biofilm_state":
        return AxisFinding(
            axis=axis, title_en="Planktonic MIC is not the biofilm endpoint", title_zh="浮游态 MIC 不是生物膜的终点",
            verdict="applies_to_all",
            driver_en="", driver_zh="",
            why_here_en=("An MIC is measured on planktonic cells. Across isolates no MBEC has been found below its own "
                         "MIC, and biofilm-state concentrations run far higher -- one P. aeruginosa study reported AMP "
                         "MBECs of 640 to >640 mg/L. Where the indication is a biofilm one, ranking candidates on "
                         "planktonic MIC ranks them on the wrong assay."),
            why_here_zh=("MIC 测的是浮游态细菌。已报道的菌株里没有一个 MBEC 低于自己的 MIC，生物膜态所需浓度高得多——"
                         "有一项铜绿假单胞菌研究里 AMP 的 MBEC 为 640 至 >640 mg/L。如果适应症本身是生物膜问题，"
                         "用浮游态 MIC 给候选排序就是用错了实验。"),
            what_to_do_en=("Decide which state the indication is in before choosing the ranking assay, and if it is a "
                           "biofilm one, add a biofilm readout rather than scaling the MIC."),
            what_to_do_zh=("先确定适应症处于哪种状态，再决定用哪个实验排序；如果是生物膜问题，要加生物膜读数，"
                           "而不是把 MIC 乘一个系数。"),
            how_to_test_en=("Grow the biofilm on the material the product actually uses, then read eradication or "
                            "adhesion on that surface; a polystyrene-plate result does not transfer to a lens."),
            how_to_test_zh=("在产品真正使用的材料上培养生物膜，再在该表面上读清除或黏附；聚苯乙烯板上的结果不能直接搬到镜片上。"),
            basis=[],
            reference="Biofilm-associated reduced susceptibility in P. aeruginosa: MIC-MBEC discordance",
            applies_to_all=True, rank_in_batch=None, batch_size=size)

    if axis == "immobilization_activity_cost":
        return AxisFinding(
            axis=axis, title_en="Activity cost of immobilization", title_zh="固定化的活性代价",
            verdict="applies_to_all",
            driver_en="", driver_zh="",
            why_here_en=("Surface-bound cationic AMPs lost about 100-fold in potency against their soluble form "
                         "(0.8-1.6 µM soluble, 0.2-3.7 mM immobilized). Species selectivity was unchanged, so the "
                         "mechanism still works -- what falls is the efficiency of membrane insertion."),
            why_here_zh=("表面固定化的阳离子 AMP 相对溶液态活性掉约 100 倍（溶液 0.8–1.6 µM，固定后 0.2–3.7 mM）。"
                         "菌种选择性没变，说明机制还在——掉的是插膜效率。"),
            what_to_do_en=("Design surface assays at the millimolar-equivalent range, and use a long flexible spacer: a "
                           "3 kDa spacer retained activity where 200-400 Da lost a further 5-20-fold. Raising peptide "
                           "surface density did not compensate, so do not spend the effort there."),
            what_to_do_zh=("表面实验按毫摩尔当量设计，并用长而柔性的 spacer：3 kDa 的 spacer 能保住活性，"
                           "200–400 Da 的会再掉 5–20 倍。提高表面密度补不回来，这个方向不值得花力气。"),
            how_to_test_en=("Compare the same peptide soluble and immobilized on the same day, and compare two spacer "
                            "lengths before optimising density."),
            how_to_test_zh="同一天比较同一条肽的溶液态与固定态；在优化密度之前，先比较两种 spacer 长度。",
            basis=[],
            reference="Immobilization Reduces the Activity of Surface-Bound Cationic AMPs, AAC 2009",
            applies_to_all=True, rank_in_batch=None, batch_size=size)

    return None


# The qualification is part of the sentence, not a footnote under it. A rank says
# where a candidate sits among these few; it is not a measurement of how much of
# anything it has, and a sentence that does not say so invites exactly the reading
# the pre-publication check refuses.
_RELATIVE_EN = ("This is a position among the {size} candidates in this batch, computed from {basis}. "
                "It is not a measurement of {topic} and not a prediction of performance.")
_RELATIVE_ZH = "这是本批 {size} 条候选之间的相对位置，由 {basis} 算出，不是对{topic}的测量，也不是性能预测。"

_TOPIC_EN = {
    "anionic_protein_masking": "how much protein this peptide will collect",
    "protein_binding": "how much of this peptide will be bound",
    "ionic_strength": "how much activity salt will cost this peptide",
    "divalent_cations": "how much cations will cost this peptide",
    "proteolysis": "how fast this peptide will be cut",
    "container_adsorption": "how much of this peptide will be lost to a wall",
    "aggregation": "how much of this peptide will come out of solution",
    "matrix_charge_complexation": "how tightly the matrix will hold this peptide",
}
_TOPIC_ZH = {
    "anionic_protein_masking": "它实际会吸附多少蛋白",
    "protein_binding": "它实际会被结合多少",
    "ionic_strength": "盐会让它损失多少活性",
    "divalent_cations": "二价阳离子会让它损失多少活性",
    "proteolysis": "它实际会被切得多快",
    "container_adsorption": "它实际会损失多少到管壁上",
    "aggregation": "它实际会析出多少",
    "matrix_charge_complexation": "基质实际会把它抓得多牢",
}
_POSITION_EN = {"lower": "the least exposed", "moderate": "in the middle", "elevated": "the most exposed"}
_POSITION_ZH = {"lower": "暴露最小", "moderate": "居中", "elevated": "暴露最大"}


def _with_statement(finding: AxisFinding, candidate_id: str, matrix: MatrixProfile) -> AxisFinding:
    """Attach the sentence to use when writing about this finding."""
    if finding.applies_to_all:
        return replace(finding,
                       statement_en=f"In {matrix.name_en}: {finding.why_here_en}",
                       statement_zh=f"在{matrix.name_zh}：{finding.why_here_zh}")
    if finding.verdict not in _POSITION_EN or not finding.rank_in_batch:
        return finding
    basis_en = ", ".join(name.replace("_", " ") for name in finding.basis) or "saved descriptors"
    basis_zh = "、".join(name.replace("_", " ") for name in finding.basis) or "已保存的描述符"
    topic_en = _TOPIC_EN.get(finding.axis, "this behaviour")
    topic_zh = _TOPIC_ZH.get(finding.axis, "该行为")
    return replace(
        finding,
        statement_en=(f"On {finding.title_en} in {matrix.name_en}, {candidate_id} is "
                      f"{_POSITION_EN[finding.verdict]} of these {finding.batch_size} "
                      f"({finding.driver_en}). "
                      + _RELATIVE_EN.format(size=finding.batch_size, basis=basis_en, topic=topic_en)),
        statement_zh=(f"在{matrix.name_zh}的{finding.title_zh}这一项上，{candidate_id} 在这 "
                      f"{finding.batch_size} 条里{_POSITION_ZH[finding.verdict]}（{finding.driver_zh}）。"
                      + _RELATIVE_ZH.format(size=finding.batch_size, basis=basis_zh, topic=topic_zh)),
    )


def assess_exposure(
    candidates: Mapping[str, Mapping[str, Any]],
    matrix: MatrixProfile,
    preservative: Optional[Preservative] = None,
) -> List[CandidateExposure]:
    """One card per candidate for one matrix, ordered by what this matrix drives.

    `candidates` maps a candidate ID to its saved descriptor values. The axes come
    from the matrix's own ordered `dominant_stressors`, which is what makes a tear
    film card open on anionic protein and a serum card open on albumin binding.
    """
    size = len(candidates)
    # An oxidising preservative replaces the polycation-competition axis: the
    # mechanism is different and so is the advice.
    axes = list(matrix.dominant_stressors)
    if preservative is not None and preservative.family == "oxidiser" and "polycation_redundancy" in axes:
        axes[axes.index("polycation_redundancy")] = "oxidative_damage"
    ranks: Dict[str, Dict[str, Optional[int]]] = {}
    for axis in axes:
        drivers = {cid: _driver_of(axis, descriptors, matrix) for cid, descriptors in candidates.items()}
        ranks[axis] = _ranked(drivers)

    results: List[CandidateExposure] = []
    for candidate_id, descriptors in candidates.items():
        findings: List[AxisFinding] = []
        for axis in axes:
            finding = _finding(axis, descriptors, matrix, ranks[axis].get(candidate_id), size, preservative)
            if finding is not None:
                findings.append(_with_statement(finding, candidate_id, matrix))
        wanted = {name for finding in findings for name in finding.basis}
        missing = sorted(name for name in wanted if _value(descriptors, name) is None)
        results.append(CandidateExposure(
            candidate_id=candidate_id, matrix_key=matrix.key,
            matrix_name_en=matrix.name_en, matrix_name_zh=matrix.name_zh,
            findings=findings, missing_descriptors=missing))
    return results


def batch_recommendation(exposures: Sequence[CandidateExposure], matrix: MatrixProfile) -> Dict[str, Any]:
    """Which candidate to put first on this matrix, and on what grounds.

    Only the axes that actually separate the batch count. A recommendation that
    silently averages in axes where every candidate scored the same would be
    ranking on noise.
    """
    if not exposures:
        return {}
    scores: Dict[str, List[int]] = {exposure.candidate_id: [] for exposure in exposures}
    separating: List[str] = []
    for exposure in exposures:
        for finding in exposure.findings:
            if finding.rank_in_batch is not None and finding.batch_size > 1:
                scores[exposure.candidate_id].append(finding.rank_in_batch)
                if finding.axis not in separating:
                    separating.append(finding.axis)
    titles_en: Dict[str, str] = {}
    titles_zh: Dict[str, str] = {}
    drivers: Dict[str, tuple[str, ...]] = {}
    for exposure in exposures:
        for finding in exposure.findings:
            titles_en.setdefault(finding.axis, finding.title_en)
            titles_zh.setdefault(finding.axis, finding.title_zh)
            drivers.setdefault(finding.axis, tuple(finding.basis))
    ranked = sorted(((sum(positions) / len(positions), cid) for cid, positions in scores.items() if positions))
    if not ranked:
        return {
            "leading_candidate": None,
            "separating_axes": [],
            "reason_en": ("No axis separates these candidates in this matrix, so this review gives no order. "
                          "The matrix-level findings still apply to all of them."),
            "reason_zh": ("在这个基质里没有任何一个轴能区分这几条候选，所以这一步不给排序。"
                          "基质层面的结论对它们同样适用。"),
        }
    leading = ranked[0][1]
    axes_en = ", ".join(titles_en.get(axis, axis) for axis in separating)
    axes_zh = "、".join(titles_zh.get(axis, axis) for axis in separating)
    # Several of these axes rank on net charge. Listing four of them without
    # saying so reads as four independent lines of evidence when it is one number
    # seen from four sides.
    shared = [axis for axis in separating if drivers.get(axis) and drivers[axis][0] == NET_CHARGE]
    caveat_en = ""
    caveat_zh = ""
    if len(shared) > 1:
        shared_en = ", ".join(titles_en.get(axis, axis) for axis in shared)
        shared_zh = "、".join(titles_zh.get(axis, axis) for axis in shared)
        caveat_en = (f" {shared_en} all rank on net charge, so they agree by construction rather than as separate "
                     "evidence.")
        caveat_zh = f" 其中{shared_zh}都是按净电荷排的，它们一致是必然的，不是几条独立证据。"
    return {
        "leading_candidate": leading,
        "separating_axes": separating,
        "reason_en": (f"{leading} is the least exposed of these {len(exposures)} on {axes_en} in "
                      f"{matrix.name_en}. This is a position within this batch, not a judgement that its exposure is "
                      "low, and it is not a prediction that it will work." + caveat_en),
        "reason_zh": (f"在{matrix.name_zh}里，{leading} 是这 {len(exposures)} 条中在{axes_zh}上暴露最小的。"
                      "这是本批次内的相对位置，不代表它的暴露程度低，也不是它会成功的预测。" + caveat_zh),
    }
