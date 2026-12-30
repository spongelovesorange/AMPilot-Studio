"""How to test an AMP so the number means something.

Standard antimicrobial susceptibility testing was built for small molecules
roughly sixty years ago, and applying it unchanged to a cationic peptide produces
numbers that are wrong in a known direction. Disk diffusion can mask activity
completely; Mueller-Hinton broth carries 17.5 g/L of casein acid hydrolysate
whose anionic amino acids precipitate cationic peptides, and MICs measured in it
have come out 3 to more than 20-fold higher than in the same broth passed through
an anion exchange column; at typical assay concentrations most of the peptide can
end up on the wall of the tube.

None of that is obscure -- it is the subject of a standardization review -- but
none of it reaches a researcher who asks this software for an experiment plan,
and a researcher who does not know it will run the routine method and get a
systematically wrong answer without any sign that something went wrong. That is
worse than omitting a step: an omitted step can be added later, a wrong number
gets believed.

So this is not a checklist of recommendations. Each row is a routine practice,
the practice for peptides, and the size of the error from not switching -- because
"use RPMI-1640" is advice a reader skips and "MHB gives MICs 3 to >20-fold too
high" is not.

It is generated rather than requested. The literature on agents skipping steps is
consistent that a model given a multi-step procedure will head for the terminal
state, and this codebase has its own example: a formulation review tool that went
uncalled through the exact turn it was built for. A condition set the model has to
remember to ask for is a condition set that will sometimes be missing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from ..formulation.matrices import MatrixProfile

# Full citations. These three carry the whole assay section, so a researcher writing a methods
# paragraph has to be able to cite them; they were title-and-year strings with no authors, no
# volume and no DOI, which is not a citation.
STANDARDIZATION = ("Mercer, Torres, Duay, Lovie, Simpson, von Kockritz-Blickwede, "
                   "de la Fuente-Nunez, O'Neil & Angeles-Boza, Antimicrobial Susceptibility "
                   "Testing of Antimicrobial Peptides to Better Predict Efficacy, "
                   "Front Cell Infect Microbiol 10:326 (2020), DOI 10.3389/fcimb.2020.00326")
ADSORPTION = ("Kristensen, Henriksen & Andresen, Adsorption of Cationic Peptides to Solid "
              "Surfaces of Glass and Plastic, PLoS ONE 10(5):e0122419 (2015), "
              "DOI 10.1371/journal.pone.0122419 -- measured by analytical HPLC on mastoparan X, "
              "melittin and magainin 2")
# Authors as far as they were verified -- "et al." rather than a list, because a longer author
# list than the sources confirmed would be an invented attribution.
INOCULUM = ("Loffredo, Savini et al., Inoculum effect of antimicrobial peptides, "
            "PNAS 118(21):e2014364118 (2021), DOI 10.1073/pnas.2014364118, PMID 34021080")


@dataclass(frozen=True)
class AssayCondition:
    """One place the routine method and the peptide method differ."""

    key: str
    topic_en: str
    topic_zh: str
    routine_en: str
    routine_zh: str
    peptide_en: str
    peptide_zh: str
    # What the number does if the routine method is used unchanged. The reason a
    # reader stops on this row rather than skimming it.
    cost_en: str
    cost_zh: str
    reference: str
    # Which work this row governs. A plan whose readouts are CFU and HPLC does
    # not measure an MIC, and a live handoff told such a researcher to use MIC50
    # as their endpoint. Saying what each row is about lets a reader skip the
    # ones that are not their experiment, without this guessing what they plan.
    scope_en: str = "any work that touches the peptide"
    scope_zh: str = "任何接触到肽的操作"
    # Set when this row was shaped by the matrix or the candidates rather than
    # being the same for every AMP.
    from_context_en: str = ""
    from_context_zh: str = ""
    # Whether getting this one wrong changes the answer by an order of magnitude or hides it
    # entirely, as opposed to shifting it. Eight rows arrive at once, unrequested, in front of
    # someone who has never run the assay -- which is about where working memory gives out --
    # so the ones that decide whether the number means anything are shown and the refinements
    # wait behind a toggle. It is a property of the row, not a guess the interface makes.
    decisive: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "key": self.key, "topic_en": self.topic_en, "topic_zh": self.topic_zh,
            "routine_en": self.routine_en, "routine_zh": self.routine_zh,
            "peptide_en": self.peptide_en, "peptide_zh": self.peptide_zh,
            "cost_en": self.cost_en, "cost_zh": self.cost_zh,
            "scope_en": self.scope_en, "scope_zh": self.scope_zh,
            "reference": self.reference,
            "from_context_en": self.from_context_en, "from_context_zh": self.from_context_zh,
            "decisive": self.decisive,
        }


def _method() -> List[AssayCondition]:
    """The rows that are the same for any cationic AMP, whatever it is tested in."""
    return [
        AssayCondition(
            key="disk_diffusion",
            decisive=True,
            scope_en="determining an MIC or MBC", scope_zh="测定 MIC / MBC 时",
            topic_en="Disk diffusion", topic_zh="纸片扩散法",
            routine_en="Zone of inhibition on agar",
            routine_zh="琼脂上量抑菌圈",
            peptide_en="Do not use it. Use broth microdilution.",
            peptide_zh="不要用。改用肉汤微量稀释法。",
            cost_en=("Cationic peptide binds the anionic components of agar and is neutralised, so disk "
                     "diffusion significantly under-estimates activity or masks it completely."),
            cost_zh="阳离子肽会与琼脂中的阴离子成分结合而被中和，纸片扩散法会严重低估活性，甚至把它完全掩盖。",
            reference=STANDARDIZATION),
        AssayCondition(
            key="medium",
            decisive=True,
            scope_en="determining an MIC or MBC", scope_zh="测定 MIC / MBC 时",
            topic_en="Growth medium", topic_zh="培养基",
            routine_en="Mueller-Hinton broth (MHB)",
            routine_zh="Mueller-Hinton 肉汤（MHB）",
            peptide_en="RPMI-1640, or MHB passed through an anion exchange column",
            peptide_zh="RPMI-1640，或经阴离子交换柱处理过的 MHB",
            cost_en=("MHB carries 17.5 g/L casein acid hydrolysate whose anionic amino acids precipitate "
                     "cationic peptides. MICs measured in standard MHB have come out 3 to >20-fold higher "
                     "than in the same broth after anion exchange."),
            cost_zh=("MHB 含 17.5 g/L 酪蛋白酸水解物，其中的阴离子氨基酸会沉淀阳离子肽。标准 MHB 测出的 MIC "
                     "比同一培养基经阴离子交换处理后高 3 到 >20 倍。"),
            reference=STANDARDIZATION),
        AssayCondition(
            key="endpoint",
            scope_en="determining an MIC or MBC", scope_zh="测定 MIC / MBC 时",
            topic_en="Endpoint", topic_zh="判读终点",
            routine_en="MIC at 100% growth inhibition",
            routine_zh="MIC，100% 生长抑制",
            peptide_en="MIC50 — the concentration giving ≥50% reduction in growth",
            peptide_zh="MIC₅₀——生长下降 ≥50% 的浓度",
            cost_en=("The Hancock method uses MIC50 as the appropriate endpoint for peptides; demanding "
                     "complete inhibition reads an active peptide as inactive."),
            cost_zh="Hancock 方法对肽用 MIC₅₀ 作为合适终点；要求完全抑制会把有活性的肽读成无效。",
            reference=STANDARDIZATION),
        AssayCondition(
            key="bicarbonate",
            scope_en="determining an MIC or MBC", scope_zh="测定 MIC / MBC 时",
            topic_en="Bicarbonate", topic_zh="碳酸氢盐",
            routine_en="Not added",
            routine_zh="不加",
            peptide_en="Supplement the broth with 25 mM (2.1 g/L)",
            peptide_zh="培养基补充 25 mM（2.1 g/L）",
            cost_en=("Human blood carries 24.90 ± 1.79 mM bicarbonate, and adding it enhanced the "
                     "membrane-permeabilising activity of AMPs including LL-37 and α-defensin. Testing "
                     "without it understates what happens physiologically."),
            cost_zh=("人血中的碳酸氢盐为 24.90 ± 1.79 mM，补充后可增强包括 LL-37 和 α-防御素在内的 AMP 的膜透化"
                     "活性。不加就会低估它在生理条件下的表现。"),
            reference=STANDARDIZATION),
        AssayCondition(
            key="strain_panel",
            decisive=True,
            scope_en="any claim that a peptide works against a species",
            scope_zh="任何说这条肽对某个菌种有效的结论",
            topic_en="Strains tested", topic_zh="测哪些菌株",
            routine_en="One laboratory type strain, often unnamed in the write-up",
            routine_zh="一株实验室标准菌，写文章时常常连编号都不提",
            peptide_en=("Name the strain with its collection number, and test several strains of the species "
                        "plus clinical isolates before the number is called an MIC against that species. Run "
                        "a reference peptide on the same plate."),
            peptide_zh=("写明菌株和保藏编号，并在同一菌种的多个菌株和临床分离株上测过，"
                        "才谈得上这条肽对这个菌种的 MIC。同一块板上放一条参考肽做对照。"),
            cost_en=("A number from one type strain is a number about that strain. Clinical isolates of the "
                     "same species differ in surface charge, LPS modification and efflux, which is where "
                     "cationic peptides lose activity, so a single-strain MIC can be the most flattering one "
                     "in the species and there is no way to tell from the plate."),
            cost_zh=("一株标准菌测出来的数，就只是那一株的数。同一菌种的临床分离株在表面电荷、"
                     "LPS 修饰和外排上差别很大，而阳离子肽恰恰在这些地方失活——"
                     "所以单株 MIC 可能正好是这个菌种里最好看的那一个，而从板子上看不出来。"),
            reference=STANDARDIZATION),
        AssayCondition(
            key="inoculum",
            scope_en="any assay read out on live bacteria",
            scope_zh="任何用活菌读数的实验",
            topic_en="Inoculum density", topic_zh="接种密度",
            routine_en="A fixed 5 × 10⁵ CFU/mL, treated as a detail",
            routine_zh="固定 5 × 10⁵ CFU/mL，当成一个细节",
            peptide_en=("Hold it constant, report it with every number, and read it at more than one density "
                        "when comparing candidates"),
            peptide_zh="固定住、每个数都报出来，比较候选时至少读两个密度",
            # Previously: "significant above 5 x 10^4 cells/mL -- which the standard inoculum
            # already exceeds". Wrong by a factor of ten and backwards in its consequence. The
            # source puts the threshold AT the standard inoculum, 5 x 10^5, and reports that
            # BELOW it the active concentrations stay essentially constant. The error pointed a
            # researcher at reducing their inoculum below standard, where the paper says there
            # is nothing to gain; the real instruction is not to go above it.
            cost_en=("The concentration needed to inhibit growth varies by more than 100-fold across initial "
                     "cell density. The effect was significant for densities ABOVE the standard inoculum of "
                     "5 × 10⁵ cells/mL, while below it the active concentrations stayed essentially constant "
                     "in the micromolar range -- so the thing to avoid is drifting above standard, not "
                     "reducing below it. Two labs reporting different numbers for the same peptide may "
                     "only be reporting different inocula."),
            cost_zh=("抑制生长所需的浓度随初始菌密度可相差 100 倍以上。效应显著出现在**高于**常规接种量 "
                     "5 × 10⁵ cells/mL 的密度上；低于这个密度时，有效浓度基本恒定，都在微摩尔量级"
                     "——所以要防的是飘到常规值以上，而不是往下调。"
                     "两个实验室对同一条肽报出不同的数，可能只是接种量不同。"),
            reference=INOCULUM),
    ]


def _labware(max_charge: Optional[float]) -> AssayCondition:
    """How much the container matters depends on how cationic the batch is."""
    context_en = context_zh = ""
    if max_charge is not None and max_charge >= 3:
        context_en = (f"The most cationic candidate here carries a net charge of about {max_charge:.1f}, "
                      "so this row is doing more work for this batch than for a neutral peptide.")
        context_zh = (f"这批里最阳离子的一条净电荷约 {max_charge:.1f}，所以这一行对你们这批的影响比对中性肽更大。")
    return AssayCondition(
        key="labware",
        decisive=True,
        topic_en="Labware and diluent", topic_zh="器皿与稀释液",
        routine_en="Polystyrene plates, plain buffer as diluent",
        routine_zh="聚苯乙烯板，普通缓冲液做稀释液",
        peptide_en=("Polypropylene or Sigmacote-treated glass; dilute in 0.01% acetic acid with 0.2% bovine "
                    "serum albumin; avoid cellulose acetate filters, whose negatively charged membrane "
                    "absorbs peptide. Polysorbate-80 can enhance activity synergistically, so if it is used "
                    "it has to be tested per peptide rather than assumed inert."),
        peptide_zh=("聚丙烯或 Sigmacote 处理过的玻璃；稀释液用 0.01% 乙酸 + 0.2% 牛血清白蛋白；避免醋酸纤维素"
                    "滤膜，其带负电的膜会吸附肽。吐温-80 可能与肽产生协同增效，所以一旦使用就要逐条测，不能默认它惰性。"),
        cost_en=("At typical assay concentrations 90% or more of a cationic peptide can be lost to the walls "
                 "of glass or polypropylene containers. The plate then holds less peptide than the label says "
                 "and the MIC comes out high for a handling reason, not a biological one."),
        cost_zh=("在常用实验浓度下，阳离子肽有 90% 以上可能损失在玻璃或聚丙烯容器壁上。孔里实际的肽比标称的少，"
                 "测出偏高的 MIC 是操作原因，不是生物学原因。"),
        reference=ADSORPTION,
        from_context_en=context_en, from_context_zh=context_zh)


def _salt(matrix: Optional[MatrixProfile]) -> AssayCondition:
    """A salt panel, anchored on the concentration this peptide will actually meet."""
    context_en = context_zh = ""
    panel_en = "0, 75 and 150 mM NaCl"
    panel_zh = "0、75、150 mM NaCl 三点"
    if matrix is not None and matrix.monovalent_mM:
        context_en = (f"{matrix.name_en} sits at about {matrix.monovalent_mM:.0f} mM, so include that point "
                      "as well as the panel.")
        context_zh = f"{matrix.name_zh}约 {matrix.monovalent_mM:.0f} mM，除三点外把这个浓度也测进去。"
    return AssayCondition(
        key="salt",
        scope_en="any activity measurement in matrix-like conditions",
        scope_zh="任何在接近基质条件下测活性的实验",
        topic_en="Salt", topic_zh="盐浓度",
        routine_en="One salt concentration, whatever the medium happens to contain",
        routine_zh="只测一个盐浓度，培养基里是多少就是多少",
        peptide_en=f"A panel: {panel_en}",
        peptide_zh=f"做一组：{panel_zh}",
        cost_en=("Concentrations above 50 mM significantly reduce the efficacy of many cationic peptides, and "
                 "salt sensitivity is peptide-specific within a family. A single point cannot tell a "
                 "salt-tolerant candidate from a salt-sensitive one."),
        cost_zh=("超过 50 mM 会显著降低很多阳离子肽的效力，而同一家族内部盐敏感性差别很大。单点测不出哪条耐盐、"
                 "哪条不耐盐。"),
        reference=STANDARDIZATION,
        from_context_en=context_en, from_context_zh=context_zh)


def _ph(matrix: Optional[MatrixProfile]) -> AssayCondition:
    context_en = context_zh = ""
    if matrix is not None:
        ph = next((c for c in matrix.conditions if "pH" in c.name_en), None)
        if ph is not None:
            context_en = f"{matrix.name_en} is at {ph.value}; test there, not only at 7.4."
            context_zh = f"{matrix.name_zh}的 pH 是 {ph.shown(True)}，要在那个 pH 下测，不能只测 7.4。"
    return AssayCondition(
        key="ph",
        scope_en="any activity measurement in matrix-like conditions",
        scope_zh="任何在接近基质条件下测活性的实验",
        topic_en="pH", topic_zh="pH",
        routine_en="pH 7.2–7.4",
        routine_zh="pH 7.2–7.4",
        peptide_en="The pH of the site the peptide is for",
        peptide_zh="按这条肽实际要去的部位的 pH",
        cost_en=("AMP activity is strongly pH-dependent: LL-37 killed 81% of C. albicans at pH 4.5 against 40% "
                 "at pH 7.2. Sites differ widely -- skin 4.0-5.9, chronic wounds 7.15-8.9, phagosomes 5.0, "
                 "infected urine up to 9.0 -- so a single physiological pH answers for none of them."),
        cost_zh=("AMP 活性强烈依赖 pH：LL-37 对白念珠菌在 pH 4.5 下杀灭 81%，在 pH 7.2 下只有 40%。各部位差别很大"
                 "——皮肤 4.0–5.9、慢性创面 7.15–8.9、吞噬体 5.0、感染尿液最高到 9.0——只测一个生理 pH 谁都代表不了。"),
        reference=STANDARDIZATION,
        from_context_en=context_en, from_context_zh=context_zh)


def assay_conditions(matrix: Optional[MatrixProfile] = None,
                     descriptors: Sequence[Dict[str, Any]] = ()) -> List[AssayCondition]:
    """The conditions this batch should be tested under, and the cost of not.

    `descriptors` are the saved per-candidate descriptor maps; only the largest
    net charge is read, to say how much the labware row matters here.
    """
    charges = [value.get("net_charge") for value in descriptors
               if isinstance(value.get("net_charge"), (int, float))]
    return _method() + [_labware(max(charges) if charges else None), _salt(matrix), _ph(matrix)]


@dataclass
class AssayConditionSet:
    matrix_key: str = ""
    matrix_name_en: str = ""
    matrix_name_zh: str = ""
    conditions: List[AssayCondition] = field(default_factory=list)
    headline_en: str = ""
    headline_zh: str = ""
    comparability_en: str = ""
    comparability_zh: str = ""
    # Where this came from, stated on the card. It arrived after a construct preview with no
    # connection to anything above it, and a researcher asked what these conditions even were:
    # the card carried the matrix it was built from and never said so. The medium for an AMP MIC
    # depends on the intended application -- that is why this is here and why it says what it
    # says -- so the environment it was derived from belongs in the first line, not in a field.
    provenance_en: str = ""
    provenance_zh: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "provenance_en": self.provenance_en, "provenance_zh": self.provenance_zh,
            "matrix_key": self.matrix_key,
            "matrix_name_en": self.matrix_name_en, "matrix_name_zh": self.matrix_name_zh,
            "conditions": [condition.as_dict() for condition in self.conditions],
            "headline_en": self.headline_en, "headline_zh": self.headline_zh,
            "comparability_en": self.comparability_en, "comparability_zh": self.comparability_zh,
        }


# Phrases that mean the routine practice is being prescribed as the plan, per row. Written
# beside the rows themselves so a new row cannot be added without deciding how to spot it.
ROUTINE_MARKERS = {
    "medium": ("MHB", "Mueller-Hinton", "Mueller Hinton", "MH \u8089\u6c64"),
    "endpoint": ("100% \u751f\u957f\u6291\u5236", "100% inhibition", "\u5b8c\u5168\u6291\u5236"),
    "disk_diffusion": ("\u7eb8\u7247\u6269\u6563", "disk diffusion", "\u6291\u83cc\u5708"),
    "labware": ("\u805a\u82ef\u4e59\u70ef", "polystyrene"),
}


# What a question is asking for, per row, when it asks the researcher to supply a parameter
# this table already specifies.
ASKED_FOR = {
    "medium": ("\u57f9\u517b\u57fa", "medium", "broth", "MHB", "RPMI"),
    "endpoint": ("\u7ec8\u70b9", "\u8bfb\u6570\u89c4\u5219", "endpoint", "MIC50", "MIC\u2085\u2080"),
    "inoculum": ("\u63a5\u79cd", "inoculum", "CFU"),
    "labware": ("\u5668\u76bf", "\u5b54\u677f", "\u7a00\u91ca\u6db2", "plate", "diluent"),
    "salt": ("\u76d0\u6d53\u5ea6", "NaCl", "salt"),
    "ph": ("pH",),
}


def already_answered_here(question: str, conditions: Sequence[AssayCondition]):
    """Rows of this table that answer a question being put to the researcher.

    A researcher who had written "我没做过抗菌肽" was asked which medium and reading rule to
    use for their MIC. This table specifies both, and was built because the routine answer is
    the wrong one for a cationic peptide. Asking them to supply it puts the decision on the
    person who said they could not make it, and the likely answer -- MHB, 100 % inhibition --
    is the one the table exists to prevent.
    """
    text = " ".join(str(question or "").split())
    return [condition for condition in conditions
            if any(marker in text for marker in ASKED_FOR.get(condition.key, ()))]


def prescribed_against_the_table(text: str, conditions: Sequence[AssayCondition]):
    """Rows whose routine practice this text prescribes, when the table says not to.

    A handoff specified "MHB 肉汤微量稀释，37°C，18 h" in its own experiment block while the
    table appended to the same document said MHB gives MICs 3 to more than 20-fold high and
    to use RPMI-1640 or anion-exchange-treated MHB. Both were in one deliverable, and the one
    a researcher acts from was the wrong one. The researcher had said they had never run this
    and asked the software to decide.

    Only the routine value counts as prescribing it: naming MHB while saying to treat it, or
    while explaining why not to use it, is the table doing its job.
    """
    lowered = " ".join(str(text or "").split())
    found = []
    for condition in conditions:
        markers = ROUTINE_MARKERS.get(condition.key)
        if not markers:
            continue
        for marker in markers:
            for at in _positions(lowered, marker):
                window = lowered[max(0, at - 60):at + 90]
                if any(cue in window for cue in ("\u9634\u79bb\u5b50\u4ea4\u6362", "anion exchange", "RPMI",
                                                 "\u4e0d\u8981\u7528", "do not use", "\u4e0d\u80fd\u76f4\u63a5",
                                                 "\u4f1a\u8ba9", "gives MICs", "\u504f\u9ad8", "instead")):
                    continue
                found.append(condition)
                break
            if found and found[-1] is condition:
                break
    return found


def _positions(text: str, marker: str):
    start = text.find(marker)
    while start >= 0:
        yield start
        start = text.find(marker, start + 1)


def condition_set(matrix: Optional[MatrixProfile] = None,
                  descriptors: Sequence[Dict[str, Any]] = ()) -> AssayConditionSet:
    conditions = assay_conditions(matrix, descriptors)
    return AssayConditionSet(
        matrix_key=matrix.key if matrix else "",
        matrix_name_en=matrix.name_en if matrix else "",
        matrix_name_zh=matrix.name_zh if matrix else "",
        conditions=conditions,
        headline_en=(f"{len(conditions)} places where routine susceptibility testing gives a cationic peptide "
                     "the wrong answer. Each row says what the routine method does, what to do instead, and how "
                     "far off the number is if nothing changes."),
        headline_zh=(f"常规药敏测试有 {len(conditions)} 处会让阳离子肽得到错误的数。每一行写的是常规怎么做、"
                     "改成怎么做、不改的话数会偏到哪里去。"),
        provenance_zh=(
            ("这几条是按**" + matrix.name_zh + "**定的——你说过这条肽要用在那里，而 AMP 的 MIC 用什么"
             "培养基、测哪些条件，取决于它最终要去的地方。现在你已经选定候选、也定了做法，"
             "接下来测出来的数要算数，就得先把下面这几条改掉。")
            if matrix and matrix.key != "saline_buffer" else
            ("这一轮还没有指定使用环境，所以下面按体外缓冲液的默认条件给出。"
             "AMP 的 MIC 取决于它最终要去的地方——等你定了用在哪（创面、气道、器械表面……），"
             "这几条要跟着改。现在给出来，是因为你已经选定候选、准备往实验走了。")),
        provenance_en=(
            ("These are set for **" + matrix.name_en + "**, the environment you named for this peptide. "
             "What medium an AMP MIC is read in, and which conditions matter, depend on where it has "
             "to work. You have a chosen candidate and a settled route, so for the next numbers to "
             "mean anything these have to change first.")
            if matrix and matrix.key != "saline_buffer" else
            ("No use environment has been set this round, so these are the defaults for a bench "
             "buffer. An AMP's MIC depends on where it ends up -- once you name the site, these "
             "follow it. They are here now because a candidate is chosen and this is heading for "
             "a bench.")),
        # The first question a reviewer or a collaborating clinical microbiologist asks about a
        # number produced this way. Every substitution above is defensible for a peptide and
        # none of them is CLSI, so the resulting MIC is not on the same scale as a breakpoint or
        # as most published MICs. Saying so here costs a sentence; not saying it costs an
        # uncomfortable conversation with someone the researcher needs.
        comparability_en=(
            "These conditions are right for a cationic peptide and they are not CLSI or EUCAST. A number "
            "read this way cannot be compared with a clinical breakpoint, or with most published MICs, "
            "which are measured in cation-adjusted Mueller-Hinton at 100% inhibition. If you will need "
            "that comparison -- for a reviewer, a collaborator, or a clinical microbiologist -- run a "
            "second plate under CLSI conditions alongside this one and report both, rather than "
            "converting between them afterwards."),
        comparability_zh=(
            "这些条件对肽是对的，但它们不是 CLSI／EUCAST。这样读出来的数不能直接和临床折点比，也不能和大多数"
            "已发表的 MIC 比——后者是在阳离子调节 Mueller-Hinton 肉汤里按 100% 抑制读的。如果你之后需要这个"
            "对比（给评审人、合作者，或临床微生物室），就在同一批里另做一块 CLSI 条件的板，两个数一起报，"
            "不要事后去换算。"))
