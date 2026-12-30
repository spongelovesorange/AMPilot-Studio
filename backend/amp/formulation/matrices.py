"""The conditions a peptide actually meets, per use environment.

The compatibility review used to take the application context as a category name
and nothing else, so "surface_coating" told it only which sentence to print. A
category cannot say whether divalent cations matter here: tear fluid carries about
0.3 mM Ca/Mg and serum carries 1-2 mM, and that one order of magnitude decides
whether cation antagonism is the first thing to worry about or a footnote.

Every number here is a measured, published property of the matrix, not a property
of any peptide, and each carries where it came from. They are population values
for a normal adult matrix; a specific formulation or a diseased state can sit well
outside them, which is why they are shown to the researcher rather than silently
used as thresholds.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .schemas import ApplicationContext


@dataclass(frozen=True)
class MatrixCondition:
    """One measured condition of a use environment.

    `value` is shown in both languages, which is right for a number and a unit
    and wrong for anything with words in it: a Chinese report read "创面渗出液的
    pH 是 7.5–9 in chronic wounds". Where the value carries prose, `value_zh`
    carries its Chinese.
    """

    name_en: str
    name_zh: str
    value: str
    source: str
    value_zh: str = ""

    def shown(self, chinese: bool) -> str:
        return (self.value_zh or self.value) if chinese else self.value


@dataclass(frozen=True)
class MatrixProfile:
    """What a peptide meets in one use environment.

    `dominant_stressors` is the ordered list of failure modes this matrix drives,
    strongest first. It is what makes the same candidate read differently in tear
    fluid and in serum; if two matrices produced the same order, the environment
    would not be doing any work.
    """

    key: str
    name_en: str
    name_zh: str
    conditions: List[MatrixCondition]
    # Ordered: the first is what to rule out before anything else.
    dominant_stressors: List[str]
    # Monovalent ionic strength in mM, and divalent cation concentration in mM.
    # Both are midpoints of the ranges in `conditions`, kept separate because they
    # act by different mechanisms and at very different concentrations.
    monovalent_mM: Optional[float] = None
    divalent_mM: Optional[float] = None
    # Total protein in mg/mL. Drives both binding losses and, where the protein is
    # anionic, masking of a cationic surface.
    protein_mg_per_ml: Optional[float] = None
    # The protease families that are actually present, in the terms the peptide
    # profile already counts cleavage sites in.
    protease_families: List[str] = field(default_factory=list)
    notes_en: str = ""
    notes_zh: str = ""
    # Whether this is a place a peptide is used, or a way of presenting it there.
    # A lens coating is built by immobilization (a technique) and used in tear
    # fluid (an environment); treating the two alike made every covalently
    # grafted catheter study count as precedent for an eye.
    is_use_environment: bool = True


TEAR_FILM = MatrixProfile(
    key="tear_film",
    name_en="Tear film / ocular surface",
    name_zh="泪液 / 眼表",
    conditions=[
        MatrixCondition("Sodium chloride", "氯化钠", "75–154 mM",
                        "Physiological tear composition ranges, US 5403598 / 5460834"),
        MatrixCondition("Calcium", "钙离子", "~0.36 mM", "Physiological tear composition, US 5403598"),
        MatrixCondition("Magnesium", "镁离子", "~0.31 mM", "Physiological tear composition, US 5403598"),
        MatrixCondition("Potassium", "钾离子", "~17.4 mM", "Physiological tear composition, US 5403598"),
        MatrixCondition("Osmolality", "渗透压", "260–330 mOsm/kg", "Physiological tear composition, US 5403598"),
        MatrixCondition("Lysozyme", "溶菌酶", "~0.65 mg/mL (65 mg%)",
                        "Basal and Reflex Human Tear Analysis II, Exp Eye Res"),
        MatrixCondition("Lactoferrin", "乳铁蛋白", "~1.4 mg/mL (137 mg%)",
                        "Basal and Reflex Human Tear Analysis II, Exp Eye Res"),
        MatrixCondition("Protein deposited on a worn lens", "镜片蛋白沉积", "482–3700 µg/lens",
                        "Effect of Deposition and Protease Digestion on AMP-Coated Contact Lenses, PMC9863661"),
    ],
    # Anionic tear protein first: lipocalin is the predominant negatively charged
    # tear protein and is the proposed mechanism for Mel4-coated lenses losing
    # activity over nights of wear. Divalent cations sit last here precisely
    # because tear fluid carries ~0.3 mM against serum's 1-2 mM.
    dominant_stressors=["anionic_protein_masking", "proteolysis", "biofilm_state", "ionic_strength", "divalent_cations"],
    monovalent_mM=115.0,
    divalent_mM=0.67,
    protein_mg_per_ml=2.5,
    protease_families=["elastase_like", "chymotrypsin_like"],
    notes_en=("Lipocalin is the predominant anionic protein in tears and can interact directly with a "
              "covalently attached cationic coating; tear-film deposition and protease digestion are the "
              "reported reasons AMP-coated lenses lose activity over nights of wear."),
    notes_zh=("脂质运载蛋白是泪液中含量最高的阴离子蛋白，会与共价接上的阳离子涂层直接作用；"
              "泪膜沉积与蛋白酶消化是文献报道的 AMP 镜片多晚佩戴后失活原因。"),
)

WOUND_EXUDATE = MatrixProfile(
    key="wound_exudate",
    name_en="Wound exudate",
    name_zh="创面渗出液",
    conditions=[
        MatrixCondition("Ionic strength", "离子强度", "~150 mM (serum-like)", "Plasma-derived exudate",
                        value_zh="约 150 mM（接近血清）"),
        MatrixCondition("Divalent cations", "二价阳离子", "1–2 mM Ca²⁺/Mg²⁺", "Plasma-derived exudate"),
        MatrixCondition("Total protein", "总蛋白", "20–50 mg/mL (albumin-dominated)", "Plasma-derived exudate",
                        value_zh="20–50 mg/mL（以白蛋白为主）"),
        MatrixCondition("Neutrophil elastase", "中性粒细胞弹性蛋白酶", "elevated in chronic wounds",
                        "Neutrophil infiltration dominates chronic wound protease load",
                        value_zh="慢性创面中升高"),
        MatrixCondition("pH", "pH", "7.5–9 in chronic wounds", "Chronic wound pH is alkaline",
                        value_zh="7.5–9"),
    ],
    dominant_stressors=["protein_binding", "proteolysis", "biofilm_state", "divalent_cations", "ionic_strength"],
    monovalent_mM=150.0,
    divalent_mM=1.5,
    protein_mg_per_ml=35.0,
    protease_families=["elastase_like", "chymotrypsin_like", "trypsin_like"],
    notes_en=("Protease load in a chronic wound is dominated by neutrophil elastase rather than trypsin, "
              "so the elastase-like site count is the one that matters here."),
    notes_zh="慢性创面的蛋白酶负荷以中性粒细胞弹性蛋白酶为主，不是胰蛋白酶，所以这里看弹性酶位点数。",
)

SERUM = MatrixProfile(
    key="serum",
    name_en="Serum / plasma",
    name_zh="血清 / 血浆",
    conditions=[
        MatrixCondition("Sodium chloride", "氯化钠", "~140 mM", "Physiological plasma"),
        MatrixCondition("Calcium", "钙离子", "~2.5 mM total, ~1.2 mM free", "Physiological plasma",
                        value_zh="总钙约 2.5 mM，游离约 1.2 mM"),
        MatrixCondition("Magnesium", "镁离子", "~0.8–1.0 mM", "Physiological plasma"),
        MatrixCondition("Albumin", "白蛋白", "35–50 mg/mL", "Physiological plasma"),
        MatrixCondition("Mg²⁺ effect on AMP MIC", "镁离子对 MIC 的影响", "up to 16-fold MIC increase at 5 mM Mg²⁺",
                        "Additivity and synergy between an antimicrobial peptide and inhibitory ions, BBA 2014", value_zh="5 mM Mg²⁺ 下 MIC 最多升高 16 倍"),
    ],
    dominant_stressors=["protein_binding", "divalent_cations", "ionic_strength", "proteolysis"],
    monovalent_mM=140.0,
    divalent_mM=2.0,
    protein_mg_per_ml=42.0,
    protease_families=["trypsin_like", "chymotrypsin_like"],
    notes_en=("Divalent cations compete with cationic peptides for LPS phosphate binding sites; serum carries "
              "roughly an order of magnitude more of them than tear fluid."),
    notes_zh="二价阳离子与阳离子肽竞争 LPS 磷酸基团结合位点；血清中的浓度比泪液高约一个数量级。",
)

SALINE_BUFFER = MatrixProfile(
    key="saline_buffer",
    name_en="Saline or buffer (in vitro)",
    name_zh="生理盐水 / 缓冲液（体外）",
    conditions=[
        MatrixCondition("Sodium chloride", "氯化钠", "~150 mM", "Physiological saline"),
        MatrixCondition("Divalent cations", "二价阳离子", "none unless added", "Physiological saline",
                        value_zh="不另加则没有"),
        MatrixCondition("Protein", "蛋白", "none unless added", "Physiological saline",
                        value_zh="不另加则没有"),
        MatrixCondition("Peptide lost to container walls", "器皿吸附损失", "≥90% at typical assay concentrations",
                        "Adsorption of Cationic Peptides to Solid Surfaces of Glass and Plastic, PLoS ONE 2015", value_zh="常用实验浓度下 ≥90%"),
    ],
    # With no protein and no protease, what actually removes peptide from a
    # protein-free buffer is the container wall -- which is why an unexplained
    # high MIC in plain buffer is so often a handling artefact.
    dominant_stressors=["container_adsorption", "ionic_strength", "aggregation"],
    monovalent_mM=150.0,
    divalent_mM=0.0,
    protein_mg_per_ml=0.0,
    protease_families=[],
    notes_en=("A protein-free buffer has nothing to block adsorption, so container loss is at its worst here and "
              "is easily mistaken for low potency."),
    notes_zh="无蛋白缓冲液里没有任何东西阻挡吸附，器皿损失在这里最严重，很容易被误读成活性差。",
)

HYDROGEL_DRESSING = MatrixProfile(
    key="hydrogel_dressing",
    name_en="Hydrogel or dressing matrix",
    name_zh="水凝胶 / 敷料基质",
    conditions=[
        MatrixCondition("Common matrix polymers", "常用基质聚合物",
                        "alginate, hyaluronic acid, carbomer, CMC — all anionic",
                        "Complexation between antimicrobial peptides and polyelectrolytes, Adv Colloid Interface Sci 2019",
                        value_zh="海藻酸、透明质酸、卡波姆、CMC——全部带负电"),
        MatrixCondition("Wound fluid loading", "创面液负载", "exudate-like once applied", "In-use condition",
                        value_zh="敷上之后接近渗出液"),
    ],
    # The matrix polymer itself is the stressor here, and it is the one axis where
    # a high charge density can be turned into an advantage rather than a loss.
    dominant_stressors=["matrix_charge_complexation", "protein_binding", "proteolysis", "ionic_strength"],
    monovalent_mM=150.0,
    divalent_mM=1.5,
    protein_mg_per_ml=35.0,
    protease_families=["elastase_like", "trypsin_like"],
    notes_en=("Most dressing polymers are anionic, so a cationic peptide forms a polyelectrolyte complex with the "
              "matrix. That can quench activity or be used deliberately for sustained release -- which of the two "
              "it is depends on the release the formulation wants."),
    notes_zh=("多数敷料聚合物带负电，阳离子肽会与基质形成聚电解质复合物。这既可能把活性压住，也可以被"
              "有意用来做缓释——是哪一种取决于这个制剂想要的释放方式。"),
    is_use_environment=False
)

MATERIAL_SURFACE = MatrixProfile(
    key="material_surface",
    name_en="Device or material surface",
    name_zh="器械 / 材料表面",
    conditions=[
        MatrixCondition("Activity cost of immobilization", "固定化的活性代价",
                        "~100-fold (soluble 0.8–1.6 µM → immobilized 0.2–3.7 mM)",
                        "Immobilization Reduces the Activity of Surface-Bound Cationic AMPs, AAC 2009",
                        value_zh="约 100 倍（溶液态 0.8–1.6 µM → 固定后 0.2–3.7 mM）"),
        MatrixCondition("Spacer length", "spacer 长度",
                        "3 kDa spacer retains activity; 200–400 Da loses a further 5–20×",
                        "Immobilization Reduces the Activity of Surface-Bound Cationic AMPs, AAC 2009",
                        value_zh="3 kDa spacer 能保住活性；200–400 Da 会再掉 5–20 倍"),
        MatrixCondition("Peptide surface density", "表面密度",
                        "does not compensate for a short spacer",
                        "Immobilization Reduces the Activity of Surface-Bound Cationic AMPs, AAC 2009", value_zh="补不回短 spacer 的损失"),
    ],
    dominant_stressors=["immobilization_activity_cost", "anionic_protein_masking", "biofilm_state", "container_adsorption"],
    protease_families=[],
    notes_en=("Immobilized peptides keep their species selectivity, so the mode of action is unchanged; what falls is "
              "the efficiency of membrane insertion, which is why flexibility beats density."),
    notes_zh=("固定化的肽保留了菌种选择性，作用机制没变；掉的是插膜效率——这就是柔性比密度更重要的原因。"),
    is_use_environment=False
)


PRESERVED_SOLUTION = MatrixProfile(
    key="preserved_solution",
    name_en="Preserved multipurpose solution",
    name_zh="含防腐剂的多功能护理液",
    conditions=[
        MatrixCondition("Preservative / disinfectant", "防腐 / 消毒体系",
                        "PHMB, or polyquaternium-1 (often with myristamidopropyl dimethylamine)",
                        "Common Ophthalmic Preservatives in Soft Contact Lens Care Products, PMID 34522149",
                        value_zh="PHMB 或聚季铵盐-1（常与十四酰胺丙基二甲胺搭配）"),
        MatrixCondition("Preservative class", "防腐剂类别",
                        "both are high-molecular-weight polycations; effective against bacteria, "
                        "minimally against fungi, not against Acanthamoeba",
                        "Common Ophthalmic Preservatives in Soft Contact Lens Care Products, PMID 34522149",
                        value_zh="两者都是高分子量聚阳离子；对细菌有效、对真菌有限、对棘阿米巴无效"),
        MatrixCondition("Surfactant", "表面活性剂",
                        "poloxamer (poly(oxyethylene)-poly(oxypropylene)), 0.01–1.0% w/v",
                        "Multi-purpose solution composition, WO2001057172A1",
                        value_zh="泊洛沙姆（聚氧乙烯-聚氧丙烯嵌段共聚物），0.01–1.0% w/v"),
        MatrixCondition("Chelator", "螯合剂", "EDTA",
                        "Multi-purpose solution composition, WO2001057172A1"),
        MatrixCondition("Effect of the chelator on a cationic peptide", "螯合剂对阳离子肽的影响",
                        "EDTA and citrate chelate inhibitory divalent cations and inactivate proteases, "
                        "raising apparent activity — the one component here that helps",
                        "Antimicrobial Susceptibility Testing of AMPs to Better Predict Efficacy, "
                        "Front Cell Infect Microbiol 2020",
                        value_zh="EDTA 与柠檬酸盐螯合抑制性二价阳离子并灭活蛋白酶，提高表观活性——这里唯一帮忙的成分"),
        MatrixCondition("Storage", "储存", "weeks to months after opening, room temperature",
                        "In-use condition for a multi-use care solution", value_zh="开封后数周至数月，室温"),
    ],
    # A second polycation is already in the bottle doing the same job, and the
    # surfactant is the other thing that binds the peptide. Shelf life, not a
    # single-timepoint kill, is what this matrix is judged on.
    dominant_stressors=["polycation_redundancy", "container_adsorption", "aggregation",
                        "ionic_strength", "proteolysis"],
    monovalent_mM=150.0,
    # EDTA is present, so free divalent cations are chelated rather than simply low.
    divalent_mM=0.0,
    protein_mg_per_ml=0.0,
    protease_families=[],
    notes_en=("PHMB and polyquaternium-1 are themselves polycationic membrane-active biocides, so a cationic "
              "peptide added here is a second polycation competing for the same anionic sites -- on the bacterium, "
              "on the lens and on the bottle. The EDTA works in the peptide's favour; the preservative and the "
              "surfactant do not."),
    notes_zh=("PHMB 与 polyquaternium-1 本身就是聚阳离子膜活性杀菌剂，所以再加一条阳离子肽，等于让第二个聚阳离子"
              "去竞争同一批阴离子位点——菌膜上的、镜片上的、瓶壁上的。EDTA 这一项对肽有利；防腐剂和表面活性剂不是。"),
    is_use_environment=True,
)

# --- Environments added 2026-09-25 -------------------------------------------
# The seven profiles above covered the eye, the wound, the bloodstream, a bench
# buffer, a dressing, a material surface and a preserved bottle. Everything else
# fell through to saline: a dairy vet asking about an intramammary infusion, a
# urology team coating a catheter, an inhaled peptide for cystic fibrosis. Saline
# is a fair bench baseline and a poor description of any of them, so the matrices
# people actually work in are modelled here, each from published composition.

RESPIRATORY_MUCUS = MatrixProfile(
    key="respiratory_mucus",
    name_en="Airway mucus / CF sputum",
    name_zh="气道黏液 / 囊性纤维化痰液",
    conditions=[
        MatrixCondition("Sodium chloride", "氯化钠", "120–150 mM",
                        "Antimicrobial Peptide Therapeutics for Cystic Fibrosis, Antimicrob Agents Chemother 2005"),
        MatrixCondition("Divalent cations", "二价阳离子", "1–2 mM",
                        "Antimicrobial Peptide Therapeutics for Cystic Fibrosis, Antimicrob Agents Chemother 2005"),
        MatrixCondition("Mucin, CF sputum", "黏蛋白（CF 痰）", "3,484–8,902 µg/mL (mean 6,454)",
                        "CF airway secretions exhibit mucin hyperconcentration, J Clin Invest",
                        value_zh="3,484–8,902 µg/mL（均值 6,454）"),
        MatrixCondition("Mucin, normal sputum", "黏蛋白（正常痰）", "1,014–4,755 µg/mL (mean 2,710)",
                        "CF airway secretions exhibit mucin hyperconcentration, J Clin Invest",
                        value_zh="1,014–4,755 µg/mL（均值 2,710）"),
        MatrixCondition("Extracellular DNA and F-actin", "胞外 DNA 与 F-肌动蛋白",
                        "Released by dead neutrophils, present at roughly 1,000-fold healthy levels",
                        "Antimicrobial Peptide Therapeutics for Cystic Fibrosis, Antimicrob Agents Chemother 2005",
                        value_zh="来自坏死中性粒细胞，约为健康水平的 1,000 倍"),
        MatrixCondition("Airway surface liquid pH", "气道表面液 pH",
                        "Reduced in CF relative to non-CF, and that alone raises viscosity",
                        "Acidic pH increases airway surface liquid viscosity in cystic fibrosis, J Clin Invest 2016",
                        value_zh="CF 比非 CF 更低，仅此一项就会升高黏度"),
    ],
    # Polyanion first, and not by a small margin: at 100 µg/mL three peptides gave
    # only about 50% kill of P. aeruginosa in 10% sputum, and in undiluted sputum
    # none of them was active at all.
    dominant_stressors=["anionic_protein_masking", "protein_binding", "proteolysis",
                        "ionic_strength", "biofilm_state", "divalent_cations"],
    monovalent_mM=135.0,
    divalent_mM=1.5,
    protein_mg_per_ml=6.5,
    protease_families=["elastase_like", "trypsin_like"],
    notes_en=("Sputum is a polyanion gel -- mucin, DNA and F-actin from dead neutrophils -- and it takes cationic "
              "peptides out of play by binding them. The size of the effect is the point: at 100 µg/mL, peptides "
              "reduced P. aeruginosa by only about 50% in 10% CF sputum, and in undiluted sputum none of three "
              "tested peptides was active. A broth MIC does not transfer here, and neither does a 10% sputum result."),
    notes_zh=("痰液是一层多聚阴离子凝胶——黏蛋白、坏死中性粒细胞释放的 DNA 和 F-肌动蛋白——会直接结合阳离子肽把它拿走。"
              "量级才是重点：100 µg/mL 的肽在 10% CF 痰里对铜绿假单胞菌只降了约 50%，在原液痰里三条受试肽全部无活性。"
              "肉汤 MIC 不能外推到这里，10% 痰的结果也不能。"),
)

MILK = MatrixProfile(
    key="milk",
    name_en="Milk (mastitis, dairy)",
    name_zh="牛奶（乳房炎、乳品）",
    conditions=[
        MatrixCondition("Fat", "脂肪", "~4.0% w/w", "Milk composition, Groupe ESA dairy course"),
        MatrixCondition("Total protein", "总蛋白", "~3.4% w/w (~34 mg/mL), casein about 80% of it",
                        "Milk composition, Groupe ESA dairy course",
                        value_zh="约 3.4% w/w（约 34 mg/mL），其中酪蛋白约占 80%"),
        MatrixCondition("Calcium", "钙", "132 mg/100 mL total (51.8 dissolved, 80.3 colloidal)",
                        "Milk composition, Groupe ESA dairy course",
                        value_zh="总量 132 mg/100 mL（可溶 51.8，胶体 80.3）"),
        MatrixCondition("Magnesium", "镁", "10.8 mg/100 mL total (7.9 dissolved, 2.9 colloidal)",
                        "Milk composition, Groupe ESA dairy course",
                        value_zh="总量 10.8 mg/100 mL（可溶 7.9，胶体 2.9）"),
        MatrixCondition("Citrate", "柠檬酸盐", "156.6 mg/100 mL total (141.6 dissolved)",
                        "Milk composition, Groupe ESA dairy course",
                        value_zh="总量 156.6 mg/100 mL（可溶 141.6）"),
        MatrixCondition("Sodium and potassium", "钠与钾", "~25 mM Na, ~38 mM K",
                        "Milk salts reference composition, bovine milk"),
        MatrixCondition("pH", "pH", "~6.7", "Fresh bovine milk"),
        MatrixCondition("Proteolysis in mastitis", "乳房炎时的蛋白水解",
                        "Plasmin activity more than doubles; somatic-cell enzymes damage casein in the udder",
                        "Mastitis in dairy cattle, compositional changes",
                        value_zh="纤溶酶活性升高一倍以上；体细胞来源的酶在乳房内即开始降解酪蛋白"),
        MatrixCondition("Mastitis shifts the salts", "乳房炎改变盐组成",
                        "Sodium and chloride rise, potassium and calcium fall",
                        "Mastitis in dairy cattle, compositional changes",
                        value_zh="钠和氯升高，钾和钙下降"),
    ],
    # Fat first. It is the one axis no other matrix here has, and it is the one
    # with a measured 88% loss behind it.
    dominant_stressors=["lipid_partitioning", "anionic_protein_masking", "protein_binding",
                        "divalent_cations", "proteolysis"],
    monovalent_mM=63.0,
    divalent_mM=3.0,
    protein_mg_per_ml=34.0,
    protease_families=["trypsin_like", "elastase_like"],
    notes_en=("Two things take a cationic peptide out of milk, and neither is ionic strength -- milk is milder than "
              "saline there. Fat: nisin at 50 U/mL lost about 33% of its activity in skim milk, about 50% at 1.29% "
              "fat and more than 88% at 12.9% fat, and homogenisation made it worse. Casein: it is anionic, it is "
              "80% of the protein, and cationic nisin binding to it is the named reason activity drops in dairy "
              "matrices. Most of the calcium and magnesium is sequestered in the micelles rather than free."),
    notes_zh=("把阳离子肽从牛奶里拿走的是两件事，都不是离子强度——在这一点上牛奶比生理盐水还温和。脂肪：尼生素 "
              "50 U/mL 在脱脂奶里损失约 33%，1.29% 脂肪约 50%，12.9% 脂肪超过 88%，均质化后更糟。酪蛋白：它带负电、"
              "占蛋白的 80%，阳离子尼生素与它结合正是乳品基质里活性下降被点名的原因。钙镁大部分被胶束螯合，游离的很少。"),
)

URINE = MatrixProfile(
    key="urine",
    name_en="Urine (UTI, catheter)",
    name_zh="尿液（尿路感染、导尿管）",
    conditions=[
        MatrixCondition("Sodium", "钠", "about 40–220 mmol/day, diet-dependent",
                        "Urine sodium reference range, Medscape",
                        value_zh="约 40–220 mmol/天，随饮食变化"),
        MatrixCondition("Potassium", "钾", "25–100 mmol/day", "Urine potassium reference range, Medscape",
                        value_zh="25–100 mmol/天"),
        MatrixCondition("Chloride, random sample", "氯（随机尿）", "about 20–40 mmol/L",
                        "Urine chloride reference range, Medscape", value_zh="约 20–40 mmol/L"),
        MatrixCondition("pH", "pH", "4.5–8.0, and up to 9.0 in infected urine",
                        "AMP susceptibility testing standardisation, Front Cell Infect Microbiol 2020",
                        value_zh="4.5–8.0；感染尿可高到 9.0"),
        MatrixCondition("Protein, healthy", "蛋白（健康）", "below about 0.15 g/day",
                        "Clinical proteinuria threshold", value_zh="低于约 0.15 g/天"),
        MatrixCondition("Protein and blood, catheterised", "蛋白与血（留置导尿）",
                        "Commonly raised; a conditioning layer forms on the catheter within hours",
                        "Catheter-associated UTI pathophysiology",
                        value_zh="常升高；导管表面数小时内就会形成一层蛋白条件化膜"),
    ],
    # Ionic strength first, but the finding that matters most here is the split
    # between what salt suppresses and what it does not.
    dominant_stressors=["ionic_strength", "biofilm_state", "protein_binding",
                        "container_adsorption", "proteolysis"],
    monovalent_mM=140.0,
    divalent_mM=3.0,
    protein_mg_per_ml=0.15,
    protease_families=["trypsin_like"],
    notes_en=("Urine is not a protein-rich matrix in a healthy person, so the constraint is salt, and it does not "
              "act on everything equally: LL-37's direct bactericidal activity is suppressed at physiological "
              "ionic strength (123–150 mM NaCl) while its anti-biofilm activity is retained at high salt. For a "
              "catheter that distinction decides the endpoint -- a peptide can fail a urine MIC and still be worth "
              "testing against biofilm formation. pH swings widely and infected urine can reach 9.0."),
    notes_zh=("健康人的尿液不是高蛋白基质，真正的约束是盐；而盐并不是对所有读数一视同仁：LL-37 的直接杀菌活性在生理"
              "离子强度（123–150 mM NaCl）下被压制，但它的抗生物膜活性在高盐下仍然保留。对导尿管项目来说这个区分直接"
              "决定用什么终点——一条肽可能过不了尿液 MIC，却仍然值得做生物膜形成实验。尿液 pH 波动很大，感染尿可到 9.0。"),
)

SALIVA = MatrixProfile(
    key="saliva",
    name_en="Saliva / oral cavity",
    name_zh="唾液 / 口腔",
    conditions=[
        MatrixCondition("Water, protein, other solutes", "水、蛋白与其他溶质",
                        "99.5% water, 0.3% protein (about 3 mg/mL), 0.2% other",
                        "A review of saliva: normal composition, flow and function, J Prosthet Dent 2001",
                        value_zh="99.5% 水，0.3% 蛋白（约 3 mg/mL），0.2% 其他"),
        MatrixCondition("Sodium", "钠", "30–50 mmol/L",
                        "A review of saliva: normal composition, flow and function, J Prosthet Dent 2001"),
        MatrixCondition("Potassium", "钾", "20–30 mmol/L",
                        "A review of saliva: normal composition, flow and function, J Prosthet Dent 2001"),
        MatrixCondition("pH, unstimulated", "pH（静息）", "6.8–7.2",
                        "A review of saliva: normal composition, flow and function, J Prosthet Dent 2001"),
        MatrixCondition("pH, stimulated", "pH（刺激后）", "7.4–7.8",
                        "A review of saliva: normal composition, flow and function, J Prosthet Dent 2001"),
        MatrixCondition("Mucins", "黏蛋白", "5–10% of salivary protein; MUC5B gel-forming, MUC7 monomeric",
                        "Salivary mucins MUC5B and MUC7",
                        value_zh="占唾液蛋白的 5–10%；MUC5B 成胶，MUC7 单体"),
        MatrixCondition("Calcium antagonism", "钙的拮抗作用",
                        "Calcium antagonised a MUC7-derived peptide against C. albicans; EDTA was synergistic",
                        "Factors affecting antimicrobial activity of MUC7 12-mer, Ann Clin Microbiol Antimicrob 2007",
                        value_zh="钙对 MUC7 衍生肽抗白念珠菌有拮抗作用；EDTA 则有协同作用"),
    ],
    dominant_stressors=["anionic_protein_masking", "proteolysis", "biofilm_state",
                        "divalent_cations", "ionic_strength"],
    monovalent_mM=65.0,
    divalent_mM=1.5,
    protein_mg_per_ml=3.0,
    protease_families=["trypsin_like", "chymotrypsin_like"],
    notes_en=("Gel-forming MUC5B and monomeric MUC7 are anionic and are what a cationic peptide meets first. Two "
              "things are worth designing around: activity is pH-dependent in the direction the mouth actually "
              "moves -- MUC7-derived peptides were more active at pH 5.40 than at 7.40 -- and calcium antagonises "
              "them while EDTA is synergistic, so the chelator in a rinse is not a neutral excipient. In "
              "periodontitis the bacteria bring their own proteases."),
    notes_zh=("成胶的 MUC5B 和单体的 MUC7 都带负电，是阳离子肽最先遇到的东西。有两点值得在设计阶段就考虑：活性随 pH "
              "变化，而且方向正是口腔实际会走的方向——MUC7 衍生肽在 pH 5.40 比 7.40 更有效；钙对它们有拮抗、EDTA 有"
              "协同，所以漱口液里的螯合剂不是中性辅料。牙周炎时细菌自己还会带来蛋白酶。"),
)

INTESTINAL = MatrixProfile(
    key="intestinal",
    name_en="Gastrointestinal tract (oral delivery)",
    name_zh="胃肠道（口服给药）",
    conditions=[
        MatrixCondition("pH along the tract", "全程 pH",
                        "Stomach 1.5–3.5, duodenum about 6, ileum 7–8, colon about 8",
                        "Barriers and strategies for oral peptide delivery",
                        value_zh="胃 1.5–3.5，十二指肠约 6，回肠 7–8，结肠约 8"),
        MatrixCondition("Bile salt, fasted", "胆盐（空腹）", "3 mM sodium taurocholate with 0.75 mM lecithin, pH 6.5",
                        "FaSSIF biorelevant medium",
                        value_zh="3 mM 牛磺胆酸钠 + 0.75 mM 卵磷脂，pH 6.5"),
        MatrixCondition("Bile salt, fed", "胆盐（进食后）", "15 mM taurocholate with 3.75–4 mM lecithin, pH 5.0",
                        "FeSSIF biorelevant medium",
                        value_zh="15 mM 牛磺胆酸 + 3.75–4 mM 卵磷脂，pH 5.0"),
        MatrixCondition("Osmolality", "渗透压", "about 270 mOsm/kg fasted, about 670 mOsm/kg fed",
                        "FaSSIF / FeSSIF biorelevant media",
                        value_zh="空腹约 270 mOsm/kg，进食后约 670 mOsm/kg"),
        MatrixCondition("Protease cascade", "蛋白酶级联",
                        "Pepsin in the stomach, then trypsin, chymotrypsin and elastase in the small intestine, "
                        "then brush-border and intracellular peptidases",
                        "Barriers and strategies for oral peptide delivery",
                        value_zh="胃里是胃蛋白酶，小肠是胰蛋白酶、糜蛋白酶和弹性蛋白酶，之后还有刷状缘和细胞内肽酶"),
        MatrixCondition("Peptide half-life", "肽的半衰期",
                        "Intestinal half-lives of peptide drugs are measured in minutes, not hours",
                        "Barriers and strategies for oral peptide delivery",
                        value_zh="肽类药物在肠道的半衰期以分钟计，不是小时"),
    ],
    # Proteolysis first and by a distance; nothing else matters if it is digested.
    dominant_stressors=["proteolysis", "lipid_partitioning", "protein_binding",
                        "ionic_strength", "aggregation"],
    monovalent_mM=140.0,
    divalent_mM=1.0,
    protein_mg_per_ml=5.0,
    protease_families=["trypsin_like", "chymotrypsin_like", "elastase_like", "pepsin_like"],
    notes_en=("An unprotected peptide taken by mouth is food. It meets pepsin at pH 1.5–3.5, then trypsin, "
              "chymotrypsin and elastase, then brush-border peptidases, and intestinal half-lives are measured in "
              "minutes. Bile salts add a surfactant phase that a hydrophobic peptide will partition into. Design "
              "here is mostly a delivery question: the sequence work that pays is proteolytic resistance."),
    notes_zh=("口服的裸肽就是食物。它先在 pH 1.5–3.5 遇到胃蛋白酶，再遇到胰蛋白酶、糜蛋白酶和弹性蛋白酶，然后是刷状缘"
              "肽酶，肠道半衰期以分钟计。胆盐还会带来一个表面活性相，疏水肽会往里分配。这里的设计主要是递送问题；序列层面"
              "真正有回报的是抗蛋白酶降解。"),
)

SKIN_SURFACE = MatrixProfile(
    key="skin_surface",
    name_en="Skin surface (topical)",
    name_zh="皮肤表面（外用）",
    conditions=[
        MatrixCondition("Surface pH", "表面 pH", "average 4.7, reported range 4.1–5.8",
                        "The skin acid mantle: an update on skin pH",
                        value_zh="平均 4.7，报道范围 4.1–5.8"),
        MatrixCondition("Sebum lipids", "皮脂脂质", "Triglycerides, wax esters, squalene and free fatty acids",
                        "Skin barrier function and the microbiome",
                        value_zh="甘油三酯、蜡酯、角鲨烯和游离脂肪酸"),
        MatrixCondition("Sweat", "汗液", "Saline, with organic acids, amino acids and urea",
                        "Skin barrier function and the microbiome",
                        value_zh="含有机酸、氨基酸和尿素的盐性液体"),
        MatrixCondition("pH dependence of a skin peptide", "皮肤肽的 pH 依赖",
                        "Dermcidin killed more than 90% of S. aureus at pH 5.5 and only 60% at pH 6.5",
                        "Dermcidin pH dependence, acid mantle review",
                        value_zh="dermcidin 在 pH 5.5 杀灭金葡菌 >90%，在 pH 6.5 只有 60%"),
    ],
    dominant_stressors=["lipid_partitioning", "container_adsorption", "aggregation",
                        "proteolysis", "ionic_strength"],
    monovalent_mM=60.0,
    divalent_mM=1.0,
    protein_mg_per_ml=1.0,
    protease_families=["trypsin_like", "chymotrypsin_like"],
    notes_en=("Intact skin is acidic and greasy, and both matter. The skin's own peptides are tuned to that pH -- "
              "dermcidin killed more than 90% of S. aureus at pH 5.5 and only 60% at pH 6.5 -- so a vehicle "
              "buffered to 7.4 out of habit can cost more than the sequence gains. Sebum lipids give a hydrophobic "
              "peptide somewhere to go that is not the bacterium. Broken skin is a different matrix: use wound "
              "exudate for that, where the pH runs alkaline instead."),
    notes_zh=("完好皮肤是酸性且含脂的，两点都重要。皮肤自己的抗菌肽就是按这个 pH 调的——dermcidin 在 pH 5.5 杀灭金葡菌"
              ">90%，pH 6.5 只有 60%——所以习惯性把载体缓冲到 7.4，损失可能比序列优化带来的收益还大。皮脂脂质给疏水肽"
              "提供了一个不是细菌的去处。破损皮肤是另一个基质：那种情况用创面渗出液，那里的 pH 反而偏碱。"),
)

VAGINAL_FLUID = MatrixProfile(
    key="vaginal_fluid",
    name_en="Vaginal fluid",
    name_zh="阴道分泌液",
    conditions=[
        MatrixCondition("pH", "pH", "3.80 ± 0.20 in healthy women; bacterial vaginosis is above 4.5",
                        "Vaginal pH measured in vivo, BMC Microbiology 2019",
                        value_zh="健康女性 3.80 ± 0.20；细菌性阴道病高于 4.5"),
        MatrixCondition("Lactate", "乳酸", "0.79% ± 0.22% w/v",
                        "Vaginal pH measured in vivo, BMC Microbiology 2019"),
        MatrixCondition("Lactic acid as a microbicide", "乳酸本身的杀菌作用",
                        "At 55–111 mM and pH 4.5 it inactivated the BV-associated bacteria tested, "
                        "with no detectable effect on vaginal lactobacilli",
                        "Lactic acid suppression of BV-associated bacteria in vaginal fluid",
                        value_zh="在 55–111 mM、pH 4.5 下可灭活受试的 BV 相关菌，对阴道乳杆菌无明显影响"),
        MatrixCondition("Simulant composition", "模拟液组成",
                        "3.5 g/L NaCl, 1.4 g/L KOH, 0.22 g/L Ca(OH)2, 0.02 g/L BSA, 2 g/L lactic acid, "
                        "1 g/L acetic acid, 0.4 g/L urea",
                        "Vaginal fluid simulant, Owen & Katz",
                        value_zh="3.5 g/L NaCl、1.4 g/L KOH、0.22 g/L Ca(OH)₂、0.02 g/L BSA、2 g/L 乳酸、"
                                 "1 g/L 乙酸、0.4 g/L 尿素"),
    ],
    dominant_stressors=["ionic_strength", "divalent_cations", "aggregation", "proteolysis"],
    monovalent_mM=85.0,
    divalent_mM=3.0,
    protein_mg_per_ml=0.02,
    protease_families=["trypsin_like"],
    notes_en=("Unusually permissive on protein -- the standard simulant carries 0.02 g/L BSA -- so the usual "
              "binding and masking story does not dominate here. The constraint is pH: healthy fluid sits at "
              "3.80 ± 0.20, and the resident lactobacilli and their lactic acid are themselves antimicrobial and "
              "are the thing you must not kill. Test at the real pH, and include a lactobacillus arm: selectivity "
              "against the commensal is the endpoint, not just the pathogen MIC."),
    notes_zh=("蛋白负荷异常低——标准模拟液只有 0.02 g/L BSA——所以通常那套结合与屏蔽的问题在这里不是主导。真正的约束是 "
              "pH：健康状态在 3.80 ± 0.20，而且常驻乳杆菌和它们产的乳酸本身就有抗菌作用，是你绝对不能杀掉的东西。"
              "要在真实 pH 下测，并且加一组乳杆菌：对共生菌的选择性才是终点，不只是病原菌的 MIC。"),
)

FOOD_MATRIX = MatrixProfile(
    key="food_matrix",
    name_en="Food matrix (biopreservation)",
    name_zh="食品基质（生物防腐）",
    conditions=[
        MatrixCondition("Fat content drives the loss", "脂肪含量决定损失",
                        "Nisin at 50 U/mL lost about 33% of activity in skim milk, about 50% at 1.29% fat "
                        "and more than 88% at 12.9% fat",
                        "Influence of fat and emulsifiers on the efficacy of nisin, J Dairy Sci 1992",
                        value_zh="尼生素 50 U/mL 在脱脂奶里损失约 33%，1.29% 脂肪约 50%，12.9% 脂肪超过 88%"),
        MatrixCondition("Homogenisation makes it worse", "均质化会加重",
                        "More fat surface area means more adsorption; nisin worked better in non-homogenised "
                        "whole milk than in homogenised",
                        "Influence of fat and emulsifiers on the efficacy of nisin, J Dairy Sci 1992",
                        value_zh="脂肪表面积越大吸附越多；尼生素在未均质全脂奶里比均质后更有效"),
        MatrixCondition("Anionic protein binding", "阴离子蛋白结合",
                        "Cationic nisin binds anionic casein, and its retention in the cheese matrix is the "
                        "named reason available activity falls",
                        "Advances in nisin use for preservation of dairy products, J Dairy Sci 2020",
                        value_zh="阳离子尼生素与阴离子酪蛋白结合；它在干酪基质中的滞留正是可用活性下降的原因"),
        MatrixCondition("Other formulation variables", "其他配方变量",
                        "NaCl, added enzymes and emulsifiers all change the result",
                        "Nisin in sliced ripened cheese: NaCl, fat and enzyme influence",
                        value_zh="NaCl、外加酶和乳化剂都会改变结果"),
    ],
    dominant_stressors=["lipid_partitioning", "anionic_protein_masking", "protein_binding",
                        "ionic_strength", "proteolysis"],
    monovalent_mM=100.0,
    divalent_mM=3.0,
    protein_mg_per_ml=30.0,
    protease_families=["trypsin_like"],
    notes_en=("The best-documented AMP failure mode in food is not resistance, it is the matrix: fat takes the "
              "peptide out of the water phase and anionic protein binds what is left. Nisin is the worked example "
              "and the numbers are large -- more than 88% of activity lost at 12.9% fat. Anything measured in "
              "broth should be re-measured in the product, at its real fat and salt, before a dose is chosen."),
    notes_zh=("食品里 AMP 失效最有文献记录的原因不是耐药，而是基质：脂肪把肽从水相里拿走，阴离子蛋白再结合掉剩下的。"
              "尼生素是研究得最透的例子，数字也很大——12.9% 脂肪下活性损失超过 88%。任何在肉汤里测出来的结果，在定剂量"
              "之前都应该在真实产品、真实脂肪和盐含量下重测一遍。"),
)


PROFILES: Dict[str, MatrixProfile] = {
    profile.key: profile
    for profile in (TEAR_FILM, WOUND_EXUDATE, SERUM, SALINE_BUFFER, HYDROGEL_DRESSING,
                    MATERIAL_SURFACE, PRESERVED_SOLUTION, RESPIRATORY_MUCUS, MILK, URINE,
                    SALIVA, INTESTINAL, SKIN_SURFACE, VAGINAL_FLUID, FOOD_MATRIX)
}

# An application context says what is being built; a matrix says what the peptide
# meets inside it. They are not the same question -- a lens coating is built on a
# material surface and used in tear fluid -- so a context maps to an ordered list
# and the review reads all of them.
CONTEXT_MATRICES: Dict[str, List[str]] = {
    ApplicationContext.WOUND.value: ["wound_exudate"],
    ApplicationContext.HYDROGEL.value: ["hydrogel_dressing", "wound_exudate"],
    ApplicationContext.TOPICAL.value: ["saline_buffer"],
    ApplicationContext.SURFACE_COATING.value: ["material_surface"],
    ApplicationContext.MATERIAL.value: ["material_surface"],
    ApplicationContext.CATHETER_COATING.value: ["material_surface", "serum"],
    ApplicationContext.LIPOSOME.value: ["serum"],
    ApplicationContext.NANOPARTICLE.value: ["serum"],
    ApplicationContext.SYSTEMIC_EXPLORATION.value: ["serum"],
    ApplicationContext.FOOD_AGRICULTURE.value: ["saline_buffer"],
    ApplicationContext.UNKNOWN.value: ["saline_buffer"],
}

# Words in the researcher's own description of the use, which say more than the
# enum does. An ocular coating and a catheter coating are both SURFACE_COATING.
MATRIX_KEYWORDS: Dict[str, tuple[str, ...]] = {
    "tear_film": ("tear", "ocular", "eye", "lens", "contact lens", "conjunctiv", "cornea",
                  "泪", "眼", "镜片", "角膜"),
    "wound_exudate": ("wound", "exudate", "ulcer", "burn", "dressing", "创", "伤口", "渗出", "烧伤", "敷料"),
    "serum": ("serum", "plasma", "blood", "systemic", "intraven", "血清", "血浆", "静脉", "全身"),
    "hydrogel_dressing": ("hydrogel", "alginate", "hyaluron", "carbomer", "carboxymethyl", "gel",
                          "水凝胶", "海藻酸", "透明质酸", "卡波姆", "凝胶"),
    "material_surface": ("coating", "immobil", "graft", "surface", "catheter", "implant", "titanium",
                         "涂层", "固定化", "偶联", "表面", "导管", "植入"),
    "saline_buffer": ("saline", "buffer", "pbs", "in vitro", "生理盐水", "缓冲液", "体外"),
    "preserved_solution": ("multipurpose solution", "care solution", "phmb", "polyhexanide",
                           "polyquaternium", "polyquad", "preservative", "disinfecting solution",
                           # 防腐剂 is the substance in the bottle; bare 防腐 also sits inside 生物防腐,
                           # which is food biopreservation and a different matrix entirely.
                           "lens case", "护理液", "多功能", "防腐剂", "消毒液", "镜盒"),
    "respiratory_mucus": ("sputum", "mucus", "airway", "lung", "pulmonary", "inhal", "nebulis", "nebuliz",
                          "cystic fibrosis", "bronch", "nasal", "sinus", "pneumonia",
                          "痰", "黏液", "气道", "肺", "吸入", "雾化", "囊性纤维化", "支气管", "鼻腔", "鼻窦"),
    "milk": ("milk", "mastitis", "intramammary", "udder", "dairy cow", "teat", "lactating",
             "牛奶", "乳汁", "乳房炎", "乳内", "乳区", "乳头", "泌乳", "奶牛"),
    # Substring matching punishes short keys: "uti" is inside "solution", and the
    # single character 尿 is inside 糖尿病, which sent a diabetic-foot wound to urine.
    "urine": ("urine", "urinary", "bladder", "catheter-associated urinary", "urethra", "cauti ",
              "尿液", "尿路", "膀胱", "导尿", "尿道", "排尿"),
    "saliva": ("saliva", "salivary", "oral cavity", "mouth", "periodont", "gingiv", "dental", "plaque",
               "mouthwash", "mouth rinse", "caries",
               "唾液", "口腔", "牙周", "牙龈", "牙菌斑", "含漱", "漱口", "龋"),
    # Not "colon" -- it is inside colonization, which this whole field says constantly.
    # Not bare "bile" either; it is inside mobile.
    "intestinal": ("oral delivery", "orally administered", "gastrointestinal", "intestin", "large intestine",
                   "duodenum", "stomach", "gastric", "bile salt", "bile acid", "feed additive", "animal feed",
                   "in-feed", "gut", "aquaculture", "pellet",
                   "口服", "胃肠", "肠道", "结肠", "十二指肠", "胆盐", "胆汁", "饲料", "水产", "养殖", "投喂"),
    "skin_surface": ("skin", "topical skin", "dermat", "eczema", "atopic", "acne", "sebum", "cutaneous",
                     "皮肤", "皮损", "皮肤科", "湿疹", "特应性", "痤疮", "皮脂"),
    "vaginal_fluid": ("vaginal", "vagina", "bacterial vaginosis", "vulvovaginal", "intravaginal",
                      "阴道", "外阴", "阴道炎"),
    # 肉 has to match 鸡胸肉 and 肉制品 without matching 肉芽组织, the granulation
    # tissue of a wound, so it is written as a pattern rather than dropped.
    "food_matrix": ("food", "meat", "cheese", "juice", "beverage", "biopreserv", "food preservation",
                    "shelf life", "nisin", "ready-to-eat",
                    "食品", "干酪", "奶酪", "果汁", "饮料", "生物防腐", "保质期", "即食", "熟食", "保鲜",
                    r"re:肉(?!芽)"),
}


def matrices_for(application_context: str, free_text: str = "") -> List[MatrixProfile]:
    """The matrices a candidate has to survive, strongest constraint first.

    The free text is the researcher's own words about the use. It is read because
    the enum cannot separate an ocular coating from a catheter coating, and those
    two meet very different protein and cation loads.
    """
    keys: List[str] = list(CONTEXT_MATRICES.get(application_context, ["saline_buffer"]))
    lowered = (free_text or "").lower()

    def hit(word: str) -> bool:
        # A few keys need a boundary a substring cannot express -- 肉 in 鸡胸肉 but not
        # in 肉芽组织 -- so a keyword may be written as a regex with an "re:" prefix.
        return bool(re.search(word[3:], lowered)) if word.startswith("re:") else word in lowered

    matched = [key for key, words in MATRIX_KEYWORDS.items() if any(hit(word) for word in words)]
    for key in matched:
        if key not in keys:
            keys.append(key)
    # Saline is the stand-in for "we do not know where this goes". Once the request
    # names somewhere real, leading with a bench buffer buries the actual environment
    # under a baseline: a milk review read "使用环境：生理盐水" first and milk second.
    # Saline stays when the researcher asked for it, or when nothing else matched.
    if len(keys) > 1 and "saline_buffer" in keys and "saline_buffer" not in matched:
        keys.remove("saline_buffer")
    # Intact skin is acidic and greasy; a wound is alkaline and protein-loaded. Both
    # match on "skin", so when the request is about a wound the wound wins and the
    # intact-skin profile is dropped rather than contradicting it.
    if "wound_exudate" in keys and "skin_surface" in keys:
        keys.remove("skin_surface")
    # Milk is a food matrix, and saying so twice adds nothing: the dairy profile is
    # the specific one and carries the same fat and casein mechanism.
    if "milk" in keys and "food_matrix" in keys:
        keys.remove("food_matrix")
    # Where the peptide is used comes before how it is presented there. Until this
    # line, which matrix led was decided by the order the keyword table happens to be
    # written in: a ready-to-eat chicken project matched "coating" and "gel" as well
    # as food, and the card led with 器械 / 材料表面 and immobilization cost, burying
    # the fat and casein axes that decide a food matrix three rows down. The
    # is_use_environment flag already draws exactly this distinction.
    keys.sort(key=lambda key: not PROFILES[key].is_use_environment if key in PROFILES else True)
    return [PROFILES[key] for key in keys if key in PROFILES]


def use_environment_choices() -> List[Dict[str, str]]:
    """The modelled environments a researcher could correct an inference to.

    Only real places a peptide is used. A technique -- immobilisation on a surface,
    loading into a dressing -- is not something to swap an environment for.
    """
    return [{"key": profile.key, "name_en": profile.name_en, "name_zh": profile.name_zh}
            for profile in PROFILES.values() if profile.is_use_environment]


def environment_was_recognised(application_context: str, free_text: str = "") -> bool:
    """Whether anything in the request actually matched a modelled environment.

    Saline is the default when nothing matches, and nothing said so. A dairy vet
    asked for an intramammary infusion and read a card headed
    "使用环境：生理盐水 / 缓冲液（体外）" -- milk is not modelled here, and fat
    partitioning and casein binding are exactly what decides that peptide. Saline
    is still a legitimate in-vitro baseline; presenting it as their environment is
    not, so the review says which of the two this is.
    """
    context = str(application_context or "").strip()
    if context and context != ApplicationContext.UNKNOWN.value and context in CONTEXT_MATRICES:
        return True
    lowered = (free_text or "").lower()
    return any(word in lowered for words in MATRIX_KEYWORDS.values() for word in words)


@dataclass(frozen=True)
class Preservative:
    """The antimicrobial already in the bottle.

    A live review of a benzalkonium-preserved eye drop told the researcher about
    PHMB, because the matrix named its preservative as a constant. The class is
    what the reasoning actually rests on -- a second polycation competes with a
    cationic peptide for the same anionic sites, and an oxidising system does
    something else entirely to Met, Cys and Trp -- so the class travels with the
    name and decides which axis applies.
    """

    key: str
    name_en: str
    name_zh: str
    # "polycation" | "oxidiser" | "other"
    family: str
    note_en: str
    note_zh: str


PRESERVATIVES: List[Preservative] = [
    Preservative("bak", "benzalkonium chloride (BAK)", "苯扎氯铵（BAK）", "polycation",
                 "A quaternary ammonium cationic surfactant, membrane-active like the peptide itself.",
                 "季铵盐类阳离子表面活性剂，和肽本身一样是膜活性的。"),
    Preservative("phmb", "PHMB (polyhexanide)", "PHMB（聚六亚甲基双胍）", "polycation",
                 "A polymeric biguanide; effective against bacteria, minimally against fungi, not against Acanthamoeba.",
                 "高分子双胍类；对细菌有效、对真菌有限、对棘阿米巴无效。"),
    Preservative("polyquaternium", "polyquaternium-1 (Polyquad)", "聚季铵盐-1（Polyquad）", "polycation",
                 "A high-molecular-weight quaternary ammonium polymer, often paired with myristamidopropyl dimethylamine.",
                 "高分子量季铵盐聚合物，常与十四酰胺丙基二甲胺搭配。"),
    Preservative("chlorhexidine", "chlorhexidine", "氯己定", "polycation",
                 "A bis-biguanide cation, the same family as PHMB.",
                 "双胍类阳离子，与 PHMB 同族。"),
    Preservative("peroxide", "hydrogen peroxide", "过氧化氢", "oxidiser",
                 "Oxidising rather than cationic; effective against all common ocular microbes including Acanthamoeba.",
                 "是氧化性而不是阳离子性；对包括棘阿米巴在内的常见眼部微生物都有效。"),
    Preservative("perborate", "sodium perborate", "过硼酸钠", "oxidiser",
                 "Releases peroxide in solution.", "在溶液中释放过氧化氢。"),
    Preservative("oxychloro", "stabilised oxychloro complex", "稳定化亚氯酸盐复合物", "oxidiser",
                 "An oxidising disappearing preservative.", "氧化性的「消失型」防腐剂。"),
]

_PRESERVATIVE_WORDS: Dict[str, tuple[str, ...]] = {
    "bak": ("benzalkonium", "bak", "苯扎氯铵", "洁尔灭"),
    "phmb": ("phmb", "polyhexanide", "polyhexamethylene biguanide", "聚六亚甲基双胍", "聚氨丙基双胍"),
    "polyquaternium": ("polyquaternium", "polyquad", "聚季铵盐"),
    "chlorhexidine": ("chlorhexidine", "氯己定", "洗必泰"),
    "peroxide": ("hydrogen peroxide", "h2o2", "过氧化氢", "双氧水"),
    "perborate": ("perborate", "过硼酸"),
    "oxychloro": ("oxychloro", "purite", "亚氯酸"),
}


def detect_preservative(free_text: str) -> Optional[Preservative]:
    """Which antimicrobial the researcher said is already in the formulation."""
    lowered = (free_text or "").lower()
    for preservative in PRESERVATIVES:
        if any(word in lowered for word in _PRESERVATIVE_WORDS.get(preservative.key, ())):
            return preservative
    return None
