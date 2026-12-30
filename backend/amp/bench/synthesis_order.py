"""What to put on the synthesis company's order form, and what each answer costs if wrong.

A first-time user reached this point with three designed peptides and a budget for two,
asked what to enter for purity, salt form and capping, and was told: purity 95% HPLC,
capping none, and for salt form -- "the same salt form". That last one cannot be entered.
The field is a dropdown reading TFA salt / acetate salt / HCl salt. The instinct behind it
was right and is preserved below; what was missing was the value.

Two of the fields that decide whether a MIC means anything were not on the form at all:

  Net peptide content. Actual peptide = gross weight x net peptide content x HPLC purity.
  A cationic peptide isolated as a TFA salt carries counter-ions and bound water, and its
  net peptide content is routinely 50-80 %. Weighing by gross mass therefore overstates the
  concentration, and the MIC comes out low -- by up to about two-fold -- with nothing on the
  plate to show it. This is the single most common way a first MIC is quietly wrong.

  The certificate of analysis. Mass spectrometry and an analytical HPLC trace are what
  separate "this peptide is inactive" from "this is not the peptide I designed".

Like the assay-condition table beside it, this is generated rather than waited for: a form
a researcher fills in without it is a form filled in wrong, and the errors are invisible
afterwards. Each row says what to enter, why, and what the number does if it is left to the
vendor's default.
"""
from __future__ import annotations

import re

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

# Fraction of gross weight that is actually peptide, for a cationic peptide isolated as a salt.
# Used only to size an order with margin, and stated as the assumption it is.
#
# 0.6 is the conservative end of what has been measured: Sikora et al., Amino Acids 50:609-619
# (2018) report 0.60-0.75 mg peptide per mg of lyophilised salt across five cationic AMPs, by a
# relative A214 method their own paper says cannot give an absolute content. GenScript's teaching
# example uses 40 %, so 0.6 is not an aggressive assumption. It stays for the quantity
# arithmetic, where under-ordering is the expensive error -- but it is NOT what the form tells
# the researcher to expect for a particular peptide. `synthesis_risk.net_peptide_content`
# computes that per sequence and per salt form, because the quantity is not constant: it falls
# as the peptide gets more cationic.
TYPICAL_NET_PEPTIDE_CONTENT = 0.6
# The routine research grade, not a literature finding. For contrast, a first GMP batch is
# typically specified at > 97 % with any single impurity < 1 %.
TYPICAL_PURITY = 0.95


# The order a researcher actually decides these in, which is not the order they were written
# in. The flat list ran purity, salt form, net content, termini, QC, quantity, lead time,
# format, and then -- last, after a storage instruction -- the rows computed from the
# sequences, which are the only content a vendor will not raise unprompted.
#
# Three segments, not four. An empty fourth segment for the plate was considered and dropped:
# the frontend omits an empty bucket while the report would print its heading, so the two
# surfaces would disagree -- which is the defect this is meant to fix, reintroduced one level
# up. The plate has its own card, and the arrival segment names it instead of restating it.
#
# This tuple fixes BOTH the segment and the rank, so nothing depends on the order the fields
# happen to be constructed in or on a sort being stable. A stable sort keyed on the segment
# alone cannot reorder rows that share a segment -- and the three appended rows share one with
# six others, so it would have been a no-op on exactly the rows it was written for.
ORDER_OF_THE_FORM = (
    # A. What molecule is this. Decided before anything is computed or ordered: every charge,
    #    mass and pI already reported assumes the answer, and the resin follows from it.
    ("termini", "molecule"),
    # B. What goes on the order. The sequence-derived notes come first because they are the
    #    only rows a vendor will not raise on their own.
    ("sequence_specific_risks", "order"),
    ("purity", "order"),
    ("salt_form", "order"),
    ("net_peptide_content", "order"),
    ("quantity", "order"),
    ("qc_documents", "order"),
    ("lead_time", "order"),
    ("comparability_across_candidates", "order"),
    # C. The day it arrives, before the first plate.
    ("concentration_basis", "arrival"),
    ("format", "arrival"),
)
ORDER_SEGMENTS = (
    {"key": "molecule",
     "title_en": "What molecule is this",
     "title_zh": "这是什么分子",
     "note_en": "Decided before anything else: every charge, mass and pI reported for these "
                "candidates assumes the answer, and so does the resin the vendor starts on.",
     "note_zh": "这一段要最先定：这批候选报出来的每一个电荷、质量和 pI 都建立在它的答案上，"
                "厂家上树脂用哪种连接臂也跟着它。"},
    {"key": "order",
     "title_en": "What goes on the order",
     "title_zh": "订单上填什么",
     "note_en": "The first row is the one a vendor will not raise unprompted; the rest are the "
                "fields their form actually asks for.",
     "note_zh": "第一行是厂家不会主动提的那一项；其余是他们表单上真正会问到的栏目。"},
    {"key": "arrival",
     "title_en": "The day it arrives, before the first plate",
     "title_zh": "到货当天，上第一块板之前",
     "note_en": "What happens on the plate is a separate decision with its own card -- the "
                "assay conditions -- and is not restated here.",
     "note_zh": "板子上怎么做是另一组决定，有它自己的卡片（测定条件），这里不重复。"},
)
_SEGMENT_INDEX = {segment["key"]: i for i, segment in enumerate(ORDER_SEGMENTS)}
_FIELD_PLACE = {key: (_SEGMENT_INDEX[segment], rank)
                for rank, (key, segment) in enumerate(ORDER_OF_THE_FORM)}
_FIELD_SEGMENT = {key: segment for key, segment in ORDER_OF_THE_FORM}


def order_the_form(fields):
    """Put the fields in the order the work happens in.

    A key this tuple does not name sorts to the end rather than raising: a form that loses a
    row because someone added one is worse than a form with a row in the wrong place. A test
    asserts the tuple names every key the form can emit, so the fallback stays unused.
    """
    return sorted(fields, key=lambda entry: _FIELD_PLACE.get(entry.key, (len(ORDER_SEGMENTS), 0)))


@dataclass
class OrderField:
    """One field on a synthesis order form."""

    key: str
    field_en: str
    field_zh: str
    # What to actually enter. A value a researcher can type or select, never a principle.
    value_en: str
    value_zh: str
    why_en: str
    why_zh: str
    # What happens to the experiment if the vendor's default is taken instead.
    cost_en: str
    cost_zh: str
    reference: str = ""
    computed_from_en: str = ""
    computed_from_zh: str = ""

    @property
    def segment(self) -> str:
        return _FIELD_SEGMENT.get(self.key, "order")

    def as_dict(self) -> Dict[str, Any]:
        return {"key": self.key,
                "field_en": self.field_en, "field_zh": self.field_zh,
                "value_en": self.value_en, "value_zh": self.value_zh,
                "why_en": self.why_en, "why_zh": self.why_zh,
                "cost_en": self.cost_en, "cost_zh": self.cost_zh,
                "reference": self.reference,
                "computed_from_en": self.computed_from_en, "computed_from_zh": self.computed_from_zh,
                "segment": self.segment}


@dataclass
class SynthesisOrderSpec:
    fields: List[OrderField] = field(default_factory=list)
    headline_en: str = ""
    headline_zh: str = ""
    route: Dict[str, Any] = field(default_factory=dict)
    # Per-candidate liabilities with their positions, for the interface to draw.
    candidates: List[Dict[str, Any]] = field(default_factory=list)
    # Set when the researcher said they cannot purify in-house. Their limit is real and the
    # consequence they drew from it is not, so the order keeps its purity grade and explains why.
    purity_capability: Dict[str, Any] = field(default_factory=dict)
    quantity_deferred: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {"fields": [entry.as_dict() for entry in self.fields],
                # Titles travel with the payload so the panel and the report cannot word the
                # same segment two ways.
                "segments": [dict(segment) for segment in ORDER_SEGMENTS],
                "headline_en": self.headline_en, "headline_zh": self.headline_zh,
                "route": self.route,
                "quantity_deferred": self.quantity_deferred,
                **({"candidates": self.candidates} if self.candidates else {}),
                **({"purity_capability": self.purity_capability} if self.purity_capability else {})}


# Solid-phase synthesis is routine to about fifty residues and degrades in yield and
# purification beyond it; recombinant expression takes over there, and for anything needing
# native disulfide folding or gram quantities. For an antimicrobial peptide the expression
# route carries its own problem -- the product is toxic to the host that makes it -- which is
# why short AMPs are almost always synthesised.
# A declared heuristic, and the audit that looked for its source says so. No primary paper ties
# 50 residues to a measured yield or purity cliff; it is the boundary of what routine custom
# services quote, and the chemical limit is sequence-dependent and much further out -- automated
# fast-flow synthesis has assembled chains up to 164 residues over 327 consecutive reactions
# (Hartrampf et al., Science 368:980-987, 2020). What 50 marks is where crude purification
# becomes the bottleneck, which is a commercial fact about quotes rather than a law of chemistry.
SOLID_PHASE_LENGTH_LIMIT = 50
# Beyond the routine limit, the next step is still CHEMICAL: convergent fragment condensation or
# native chemical ligation, which needs a Cys at the junction or accepts epimerisation risk.
# Routing a 60-residue peptide straight to a plasmid skips the route a peptide chemist would
# actually take.
CONVERGENT_SYNTHESIS_LENGTH_LIMIT = 120
DISULFIDE_FOLDING_CYSTEINES = 4
# Kept for the note it prints, NOT as a trigger. 500 mg is an ordinary research order at every
# vendor surveyed, and routing to recombinant expression on quantity alone sent a researcher to
# build a plasmid for something a synthesis company would simply have quoted.
GRAM_SCALE_MG = 500.0



# What a peptide vendor actually sells, as the grades appear on an order form. Purity is a line
# the customer fills in, not a property of the customer's own equipment.
PURITY_GRADES = ("crude", "desalted", ">= 75 %", ">= 85 %", ">= 95 %", ">= 98 %")
# The researcher's own words for having no purification capability of their own.
# 制备型 HPLC is the ordinary Chinese term, more common than 制备 HPLC, and the pattern that
# required them to be adjacent missed it over the single character 型 -- so a researcher who
# wrote 我们实验室没有制备型 HPLC，所以我打算直接订粗品 got a careful answer about crude peptide
# that never addressed their actual reasoning. 半制备 and 制备级 are the same word again.
NO_IN_HOUSE_PURIFICATION = re.compile(
    r"没有(?:[半]?制备(?:型|级)?|prep)?\s*(?:型\s*)?HPLC|没有?\s*HPLC|做不了(?:精纯|纯化)|"
    r"只能(?:拿到|做到|是)?\s*粗品|无法(?:自[己行])?纯化|纯度只能|"
    r"自己(?:跑|过)(?:个)?柱子|回来(?:自己)?(?:跑|过)(?:个)?柱子|"
    r"\bno (?:semi-?)?prep(?:arative)?\s*HPLC\b|\bno HPLC\b|"
    r"\bcannot purify\b|\bcrude only\b", re.IGNORECASE)


def no_in_house_purification(text):
    """The researcher's own phrase saying they cannot purify, or ''."""
    found = NO_IN_HOUSE_PURIFICATION.search(str(text or ""))
    return found.group(0) if found else ""


# Used only before selected molecular forms exist. Once candidates are saved,
# their recorded chemistry takes precedence over mentions in older chat turns.
AMIDATION_ASKED_FOR = re.compile(
    r"C\s*[-端]?\s*(?:端)?\s*酰胺化|酰胺化|酰胺封端|"
    r"\bC-?term(?:inal|inus)?\s*amid(?:e|ation|ated)\b|\bamidat(?:e|ed|ion)\b|"
    r"-?NH2\s*(?:封端|terminus|end)?", re.IGNORECASE)


def amidation_the_researcher_asked_for(text):
    """The researcher's own phrase asking for a C-terminal amide, or ''."""
    found = AMIDATION_ASKED_FOR.search(str(text or ""))
    return found.group(0) if found else ""


# "先每条做 10 mg", "各订 5mg", "10 毫克/条" -- a quantity the researcher has already decided on,
# per candidate. Only per-candidate phrasings, because a batch total is a different number and
# guessing which one they meant is worse than saying nothing.
STATED_QUANTITY = re.compile(
    r"(?:每条|各|每个|每种)?\s*(?:先)?\s*(?:做|订|买|合成|来)?\s*"
    r"(\d+(?:\.\d+)?)\s*(?:mg|毫克)\s*(?:/\s*(?:条|个|种))?", re.IGNORECASE)


def quantity_the_researcher_named(text):
    """Milligrams per candidate they have already said they want, or None.

    Only when the phrasing is per-candidate: 每条 10 mg, 各 5mg, 10 毫克/条. A bare "40 mg" could
    be the batch total, and sizing an order from a number that might mean something else is
    worse than leaving the field to the arithmetic.
    """
    for match in STATED_QUANTITY.finditer(str(text or "")):
        whole = match.group(0)
        if not re.search(r"每条|每个|每种|各|/\s*(?:条|个|种)", whole):
            continue
        try:
            value = float(match.group(1))
        except (TypeError, ValueError):
            continue
        if 0 < value <= 10000:
            return value
    return None


def quantity_is_deferred(text):
    """Honor an explicit open quantity instead of silently applying assay defaults."""
    text = str(text or "")
    changes = []
    pattern = (r"\b(?:leave|keep)\b[^.\n]{0,30}\b(?:quantit(?:y|ies)|amounts?|material budget)\b"
               r"[^.\n]{0,25}\b(?:open|unset|undecided|unspecified)\b"
               r"|(?:数量|订购量|采购量|用量).{0,8}(?:留空|未定|不定|暂不确定|暂不计算)")
    for match in re.finditer(pattern, text, re.I):
        before = text[max(0, match.start() - 12):match.start()].lower()
        if not re.search(r"(?:not|don't|don’t|不要)\s*$", before):
            changes.append((match.end(), True))
    for match in STATED_QUANTITY.finditer(text):
        if re.search(r"每条|每个|每种|各|/\s*(?:条|个|种)", match.group(0)):
            changes.append((match.end(), False))
    for match in re.finditer(r"\d+(?:\.\d+)?\s*mg\s*(?:per|/)\s*(?:candidate|peptide)\b", text, re.I):
        changes.append((match.end(), False))
    return max(changes, default=(0, False))[1]


def _against_what_they_said(gross, asked_for, candidate_count, *, chinese):
    """Their own number beside the one the plate needs.

    A live order table printed "每条候选约 6.7 mg" while the prose two sections above said
    "如果按你说的 10 mg/条下单 ... 足够". Both were right and both were reasoned, and the table
    never mentioned that they had already named a figure -- so the deliverable they forward to
    a synthesis company carried a quantity that quietly disagreed with what they had asked for.
    """
    if not gross or not asked_for:
        return ""
    total = round(asked_for * candidate_count, 1)
    if asked_for >= gross:
        return ((f"。你说的每条 {asked_for:g} mg 比这个多，按你的数下单就行"
                 f"（{candidate_count} 条 {total:g} mg），余量留给复测和溶血对照")
                if chinese else
                (f". You said {asked_for:g} mg per candidate, which is more than this -- order "
                 f"yours ({total:g} mg for {candidate_count}); the margin covers a repeat and a "
                 f"haemolysis control"))
    return ((f"。你说的每条 {asked_for:g} mg **低于**这个数，按它下单跑完这块板就没有余量了，"
             f"补一次重复就要重新下单")
            if chinese else
            (f". You said {asked_for:g} mg per candidate, which is **below** this -- ordering that "
             f"leaves nothing spare once the plate is run, and a single repeat means reordering"))


def purity_is_the_vendors_job(stated_phrase, chinese=False):
    """Their constraint is real; the consequence they drew from it is not.

    A researcher opened with "实验室没有制备 HPLC，所以拿到的肽只能是粗品纯度". The order form's
    purity line is a fixed ">= 95 % by analytical RP-HPLC" and synthesis_order took no argument
    that could have heard them, so their stated limit could not reach the deliverable at all.

    Adding a parameter so the form could print "crude" would have been the wrong fix. Purity is
    a grade the customer selects and the vendor delivers -- crude, desalted, >= 75, 85, 95 or
    98 % -- and the purification is the vendor's work, done on their equipment, with an HPLC
    chromatogram, a mass spectrum and a certificate of analysis shipped with the vial. Owning no
    preparative HPLC limits what this lab can purify in-house. It does not limit what they can
    order, and it does not stop them verifying what arrived, because the trace comes with it.

    That matters because this field's own cost line says a crude peptide gives an MIC that may
    belong to a deletion sequence or a synthesis by-product. Printing "crude" on their order
    because they asked would have used their misunderstanding to spend their experiment.
    """
    if chinese:
        return {"stated": stated_phrase,
                "the_constraint_is_real": "你们没有自主纯化能力，这是真的。",
                "the_consequence_is_not": (
                    "但这不限制你们能订到的纯度。纯度是订单上由客户指定的等级"
                    "（粗品／脱盐／≥75%／≥85%／≥95%／≥98%），纯化是合成公司用他们的设备做的。"
                    "而且每单都附 HPLC 图谱、质谱和 CoA——所以你们不需要自己有 HPLC 也能核对拿到的是什么。"),
                "why_it_matters": (
                    "这一栏自己的代价说明写着：粗品或仅脱盐的肽，测出来的 MIC 可能属于缺失序列或"
                    "合成副产物，而不是你设计的那条序列。按一个不存在的限制去订粗品，"
                    "花掉的是你们的实验，不是省下的钱。"),
                "what_your_equipment_does_limit": (
                    "没有 HPLC 真正限制的是：拿到货之后你们自己没法复检纯度、也没法在实验中途"
                    "重新纯化降解掉的样品。所以要向供应商索取 CoA 和图谱原件，并按批次留样。")}
    return {"stated": stated_phrase,
            "the_constraint_is_real": "Having no in-house purification is a real limit.",
            "the_consequence_is_not": (
                "It does not limit the purity you can order. Purity is a grade the customer "
                "specifies -- crude, desalted, >= 75, 85, 95 or 98 % -- and the purification is the "
                "vendor's work on the vendor's equipment. An HPLC chromatogram, a mass spectrum and "
                "a certificate of analysis ship with the vial, so you can check what arrived without "
                "owning an HPLC."),
            "why_it_matters": (
                "This field's own cost line says a crude or merely desalted peptide can give an MIC "
                "belonging to a deletion sequence or a synthesis by-product rather than to the "
                "sequence you designed. Ordering crude because of a limit that does not apply spends "
                "the experiment, not the budget."),
            "what_your_equipment_does_limit": (
                "What no HPLC does limit: you cannot re-check purity yourself once it arrives, and "
                "you cannot re-purify a degraded sample mid-study. So ask the vendor for the CoA and "
                "the original traces, and retain a sample from each lot.")}

def recommended_route(length=None, cysteines=None, quantity_mg=None, decided=None):
    """Which production route this molecule takes, and why -- before anyone asks.

    The existing route menu describes what each route includes and excludes ("not included:
    plasmid map") and keys the choice on what the wetlab wants. Someone who has never made a
    peptide does not know what to want, and in a live run the route was chosen correctly and
    silently: the researcher only learned there had been a choice by asking afterwards why
    there was no plasmid. The decision is a property of the molecule, so it is computed.
    """
    # A decision already made outranks the molecule. This function reads length, cysteines and
    # quantity, which is right when nobody has chosen -- and wrong once they have. A researcher
    # opened with "走大肠杆菌重组表达，不走固相合成", picked His6-SUMO, and had a plasmid designed
    # and saved; the handoff still carried a generated section reading "走化学合成（固相）...
    # 这条路线没有质粒、也没有表达构建——没有东西被构建，所以也就没有图可画", in a document that
    # contained the plasmid. One deliverable, two answers, and the wrong one was the instruction.
    if decided == "recombinant_expression":
        # The contrast was written with an example length in it -- "a 45-residue peptide would
        # be synthesised" -- and printed into a handoff about 12-18 aa candidates as though 45
        # were a fact about them. An illustration inside a generated sentence reads as data.
        # So it is said about this batch or not at all.
        would_synthesise = isinstance(length, int) and length <= SOLID_PHASE_LENGTH_LIMIT
        contrast_en = (f" On length and cysteine count alone, at {length} residues these would be "
                       "synthesised; the choice here was made for other reasons."
                       if would_synthesise else "")
        contrast_zh = (f"单看长度和半胱氨酸数，{length} 个残基本来会走固相合成；"
                       "这里的选择是出于别的理由做出的。" if would_synthesise else "")
        return {"route": "recombinant_expression", "produces_a_plasmid": True,
                "from_a_decision": True,
                "why_en": ("This is the route chosen in this research, not one inferred from the "
                           "molecule." + contrast_en + " A construct has been designed against it."),
                "why_zh": ("这是本研究里已经选定的路线，不是从分子本身推出来的。"
                           + contrast_zh + "而且已经按它设计了构建。")}
    if decided == "chemical_synthesis":
        return {"route": "chemical_synthesis", "produces_a_plasmid": False,
                "from_a_decision": True,
                "why_en": "This is the route chosen in this research.",
                "why_zh": "这是本研究里已经选定的路线。"}
    reasons_en, reasons_zh = [], []
    expression = False
    if isinstance(length, int) and length > CONVERGENT_SYNTHESIS_LENGTH_LIMIT:
        expression = True
        reasons_en.append(f"{length} residues is past what even convergent chemical routes reach "
                          f"routinely (~{CONVERGENT_SYNTHESIS_LENGTH_LIMIT})")
        reasons_zh.append(f"{length} 个残基已经超过连会聚式化学路线也难以常规覆盖的范围"
                          f"（~{CONVERGENT_SYNTHESIS_LENGTH_LIMIT}）")
    if isinstance(cysteines, int) and not isinstance(cysteines, bool) and cysteines >= DISULFIDE_FOLDING_CYSTEINES:
        expression = True
        pairs = cysteines // 2
        isomers = 1
        for odd in range(2 * pairs - 1, 0, -2):
            isomers *= odd
        reasons_en.append(f"{cysteines} cysteines allow {isomers} distinct disulfide pairings, and only "
                          "one of them is the molecule you designed; synthesis can reach it with "
                          "regioselective protection, expression folds it more reliably")
        reasons_zh.append(f"{cysteines} 个半胱氨酸可以配出 {isomers} 种不同的二硫键配对，"
                          "而其中只有一种是你设计的那个分子；"
                          "合成可以靠区域选择性保护做到，表达折叠得更可靠")
    scale_note_en = scale_note_zh = ""
    if isinstance(quantity_mg, (int, float)) and quantity_mg >= GRAM_SCALE_MG:
        # A note, not a reason. This used to set expression = True, which routed an ordinary
        # research order to plasmid construction on quantity alone.
        scale_note_en = (f" At {quantity_mg:g} mg, ask for tiered pricing: the per-milligram cost "
                         "falls with scale and synthesis cost stops being linear somewhere above "
                         "this, but every vendor surveyed quotes this quantity as routine custom "
                         "synthesis.")
        scale_note_zh = (f"另外，{quantity_mg:g} mg 这个量要问阶梯报价："
                         "每毫克单价随规模下降，合成成本在这个量以上某处不再线性；"
                         "但所调研的每一家供应商都把这个量当作常规定制合成来报价。")
    if expression:
        return {"route": "recombinant_expression", "produces_a_plasmid": True,
                # Said here because the opposite was said to a researcher choosing a length
                # window: a shorter peptide was offered as easier to express. Within this range
                # length is not what decides expression. Short peptides are more exposed to host
                # proteases, not less -- which is why the fusion partner exists -- and the
                # partner's own size is what trades against final yield.
                "length_is_not_the_expression_constraint": (
                    "在 12–50 残基这个范围里，长度不是表达的瓶颈。"
                    "短肽反而更容易被宿主蛋白酶降解，融合标签存在的理由正是保护它、同时挡住它对宿主的毒性；"
                    "真正和产量对冲的是融合伙伴本身的大小，不是肽的长度。"),
                "why_en": "Recombinant expression, because " + "; ".join(reasons_en) + ". Note that an "
                          "antimicrobial peptide is toxic to the host expressing it, so this route needs a "
                          "fusion partner and a cleavage step -- that is part of the construct design, not a "
                          "detail.",
                "why_zh": "走重组表达，因为" + "；".join(reasons_zh) + "。注意抗菌肽对表达它的宿主本身有毒，"
                          "所以这条路线需要融合标签和切割步骤——这是构建设计的一部分，不是细节。"}
    detail_en = (f"{length} residues" if isinstance(length, int) else "a short linear peptide")
    detail_zh = (f"{length} 个残基" if isinstance(length, int) else "一条短的线性肽")
    # "No cysteines" and "nobody counted" are different statements, and only one of them is
    # safe to put in a report: a peptide with four cysteines routed to synthesis on the
    # strength of an assumed zero would be a confident wrong answer.
    cys_en = ("no cysteines" if cysteines == 0 else
              f"{cysteines} cysteine(s)" if isinstance(cysteines, int) else
              "a cysteine count this report does not hold")
    cys_zh = ("不含半胱氨酸" if cysteines == 0 else
              f"{cysteines} 个半胱氨酸" if isinstance(cysteines, int) else
              "半胱氨酸数目本报告没有记录")
    # Between the routine limit and the convergent one it is still chemistry, and saying so is
    # the difference between "order this" and "go build a plasmid". A 60-residue peptide was
    # being routed to expression by a threshold that only marks where quotes stop being routine.
    convergent = isinstance(length, int) and length > SOLID_PHASE_LENGTH_LIMIT
    routine_en = (f"past the ~{SOLID_PHASE_LENGTH_LIMIT} residues that custom services quote as "
                  "routine, so expect a convergent route -- fragment condensation or native "
                  "chemical ligation -- rather than one continuous chain, and ask the vendor "
                  "which they will use" if convergent else
                  "well inside what synthesis does routinely")
    routine_zh = (f"超过了定制服务按常规报价的 ~{SOLID_PHASE_LENGTH_LIMIT} 残基，"
                  "所以要预期走会聚式路线——片段缩合或天然化学连接——而不是一条连续链组装，"
                  "下单时问清供应商用哪一种" if convergent else "完全在合成的常规能力之内")
    return {"route": "chemical_synthesis", "produces_a_plasmid": False,
            "needs_a_convergent_route": bool(convergent),
            "why_en": f"Chemical synthesis (solid-phase), because at {detail_en} with "
                      f"{cys_en} it is {routine_en}, and "
                      "it gives a defined product in weeks rather than months. There is no plasmid and no "
                      "expression construct on this route -- nothing is being built, so nothing is drawn. "
                      "Expression would become the answer past about "
                      f"{CONVERGENT_SYNTHESIS_LENGTH_LIMIT} residues, or with a disulfide pattern that has "
                      "to fold natively." + scale_note_en
                      + ("" if isinstance(cysteines, int) else
                         " Check the cysteine count before acting on this: four or more that have to fold "
                         "natively would change the answer."),
            "why_zh": f"走化学合成（固相），因为它是 {detail_zh}、{cys_zh}，"
                      f"{routine_zh}，几周就能拿到成分明确的产品。"
                      "这条路线没有质粒、也没有表达构建——没有东西被构建，所以也就没有图可画。"
                      f"要改走表达，得是超过约 {CONVERGENT_SYNTHESIS_LENGTH_LIMIT} 个残基，"
                      "或者有必须天然折叠的二硫键模式。"
                      + scale_note_zh
                      + ("" if isinstance(cysteines, int) else
                         "这一条要先确认半胱氨酸数目：4 个及以上且需要天然折叠，结论就会变。")}


# The top concentration a haemolysis plate runs to, MEASURED from this repository's own data
# rather than assumed. Every one of the 513 right-censored HC50 records in the training corpus
# is censored precisely because its assay stopped before reaching HC50 -- so the bound it
# carries IS the top concentration that plate ran to. The median is 200 ug/mL (p75 334, p90
# 500, max 1000) against the 128 ug/mL default for a first antibacterial panel.
#
# This is why the quantity below used to be wrong in a way its own text admitted: the cost line
# said the usual reason a researcher has to reorder is that "a repeat or a hemolysis control
# cannot be run", and then the arithmetic sized the order for the antibacterial arm alone. A
# haemolysis arm needs MORE peptide per plate than the MIC arm, not less.
HAEMOLYSIS_TOP_UG_PER_ML = 200.0
HAEMOLYSIS_TOP_REFERENCE = (
    "Calculated from this repository's own haemolysis corpus: the median right-censored bound "
    "across the 513 censored HC50 training records, each of which records the concentration its "
    "assay stopped at (p75 334, p90 500 ug/mL). Not a literature recommendation -- a "
    "measurement of what published haemolysis assays actually ran to")


def assay_arms(top_ug_per_ml: float, stock_ml: float, replicates: int, *,
               organisms: int = 1, haemolysis: bool = False) -> List[Dict[str, Any]]:
    """The plates this order has to cover, one entry per arm, each with its own top well.

    Sizing an order is not one multiplication, because a screen is not one plate. The
    antibacterial arm scales with the number of organisms tested; the haemolysis arm runs to a
    higher top concentration than the MIC arm does and so costs more per plate.

    Cytotoxicity is deliberately NOT an arm here. It belongs in a full screen and this
    repository has no measured top concentration for it -- the IC50 corpus carries no censored
    bounds to take a median from -- and a quantity is not a place to put a number that has no
    source. The order form says so in words instead.
    """
    arms: List[Dict[str, Any]] = []
    if top_ug_per_ml and top_ug_per_ml > 0:
        plates = max(int(organisms or 1), 1)
        arms.append({
            "key": "antibacterial",
            # The count is stated even when it is one. Saying "Antibacterial MIC" and meaning
            # "against a single organism" is how a researcher planning a three-strain panel
            # orders a third of what they need on the arm the figure DOES cover.
            "name_en": (f"Antibacterial MIC against {plates} organism"
                        + ("" if plates == 1 else "s")),
            "name_zh": f"抗菌 MIC，{plates} 个菌株",
            "top_ug_per_ml": float(top_ug_per_ml),
            "plates": plates,
            "net_mg": (top_ug_per_ml * 10.0 * stock_ml * replicates * plates) / 1000.0,
        })
    if haemolysis:
        arms.append({
            "key": "haemolysis",
            "name_en": "Haemolysis (HC50)",
            "name_zh": "溶血（HC50）",
            "top_ug_per_ml": HAEMOLYSIS_TOP_UG_PER_ML,
            "plates": 1,
            "net_mg": (HAEMOLYSIS_TOP_UG_PER_ML * 10.0 * stock_ml * replicates) / 1000.0,
        })
    return arms


def _arms_not_covered(haemolysis: bool, cytotoxicity: bool, *, chinese: bool,
                      haemolysis_adds_mg: float = 0.0,
                      per_organism_mg: float = 0.0, organisms: int = 1) -> str:
    """Say what this figure does NOT buy, by name, and what adding it would cost.

    A quantity that silently covers one arm reads as covering the screen. The arms left out are
    the ones the cost line has always named as the reason people reorder, so they are stated
    here rather than left to be discovered after the vial arrives.

    The haemolysis arm gets its milligrams PRICED rather than assumed either way. Sizing it in
    silently would inflate an order five-fold on this module's own authority; leaving it out
    silently is the failure above. Which assays get run is the researcher's decision and it
    costs them money, the same principle the route and candidate gates already hold -- so the
    arithmetic for both options goes on the form and the choice stays theirs.
    """
    missing = []
    # Additional organisms, priced rather than guessed. This repository models ONE target
    # organism per piece of research (`research.py` passes a single-element target list), so
    # the figure is right for what the rest of the system assumes and wrong for the panel a
    # real antibacterial screen runs. Naming the increment is what lets a researcher correct it
    # without having to re-derive the arithmetic.
    if per_organism_mg:
        missing.append((f"any organism beyond the {organisms} it is sized for -- each further "
                        f"one adds about {per_organism_mg:g} mg per candidate",
                        f"第 {organisms + 1} 个及以后的菌株——上面这个数只按 {organisms} 个菌株算，"
                        f"每多一个，每条候选大约多 {per_organism_mg:g} mg"))
    if not haemolysis:
        adds_en = (f", which would add about {haemolysis_adds_mg:g} mg per candidate"
                   if haemolysis_adds_mg else "")
        adds_zh = (f"，加上它每条候选大约多 {haemolysis_adds_mg:g} mg"
                   if haemolysis_adds_mg else "")
        missing.append((f"a haemolysis arm (its plates run to a higher top concentration, "
                        f"about {HAEMOLYSIS_TOP_UG_PER_ML:g} ug/mL{adds_en})",
                        f"溶血实验（它的板子要跑到更高浓度，约 {HAEMOLYSIS_TOP_UG_PER_ML:g} µg/mL{adds_zh}）"))
    if not cytotoxicity:
        # No measured top concentration exists for this one, so no milligrams are offered.
        missing.append(("a mammalian cytotoxicity arm -- no quantity is offered for it because "
                        "this repository has no measured top concentration to size it from, so "
                        "take that number from your own protocol and add it",
                        "哺乳动物细胞毒性实验——这一项不给毫克数，因为本仓库没有可用于反推的实测最高浓度；"
                        "请按你们自己的方案补上这个数"))
    if not missing:
        return ""
    if chinese:
        return " 这个数不包含：" + "；".join(z for _, z in missing) + "。"
    return " This figure does NOT cover: " + "; ".join(e for e, _ in missing) + "."


def _quantity(mass_da, top_ug_per_ml, stock_ml, replicates, *,
              organisms: int = 1, haemolysis: bool = False):
    """Gross milligrams to order, from the top concentration the plates actually need.

    Stated as arithmetic rather than a rule of thumb, because the two factors that make the
    gross figure larger than the obvious one -- net peptide content and purity -- are the
    same two the form does not ask about.
    """
    arms = assay_arms(top_ug_per_ml, stock_ml, replicates,
                      organisms=organisms, haemolysis=haemolysis)
    if not arms:
        return None
    # A 10x stock covers the top well of a doubling series with the dilution headroom a
    # microdilution plate needs.
    net_mg = sum(arm["net_mg"] for arm in arms)
    gross_mg = net_mg / (TYPICAL_NET_PEPTIDE_CONTENT * TYPICAL_PURITY)
    return max(round(gross_mg, 1), 1.0)




def _order_molecule(entry):
    """Keep the selected molecular form beside its sequence all the way to export."""
    from amp.tools.sequence_utils import normalize_sequence, calculate_sequence_metrics
    from amp.analysis.candidate_evidence_dossier import build_candidate_chemistry, build_chemistry_dependent_metrics
    row = entry if isinstance(entry, dict) else {"sequence": str(entry or "")}
    seq = normalize_sequence(row.get("sequence") or "")
    chemistry = build_candidate_chemistry(row, seq)
    mass = row.get("average_mass_da")
    if mass is None:
        mass = build_chemistry_dependent_metrics(chemistry, seq).get("average_mass", {}).get("value")
    if not isinstance(entry, dict):
        # Preserve the historical sequence-only API; callers with a saved
        # candidate pass the whole row and its chemistry-aware mass instead.
        mass = calculate_sequence_metrics(seq).get("molecular_weight")
    return seq, chemistry, float(mass or 0.0)


def sequence_annotations(sequences, *, counterion: str = "acetate",
                         gross_mg: float = 0.0,
                         top_ug_per_ml: float = 128.0,
                         predicted_mic_um=None) -> List[Dict[str, Any]]:
    """Per-candidate structure for the interface to draw, not prose for a model to relay.

    The recombinant route has had a plasmid map since the beginning: a researcher who picks it
    sees the construct, with the fusion partner and the cleavage site drawn where they sit.
    Someone who picks chemical synthesis got the same eleven paragraphs of advice whatever they
    designed, and had to find "Asp-Gly at position 17" in a sentence.

    This returns where each liability actually IS, so the interface can mark the residue. Every
    marker carries the same evidence the order form carries; nothing is computed here that
    synthesis_risk does not already compute, because two copies of a rule is how they diverge.
    """
    from amp.bench.synthesis_risk import (ASPARTIMIDE_MASS_SHIFT_DA, PIPERIDIDE_MASS_SHIFT_DA,
                                          aspartimide_sites, basic_sites, cleavage_cocktail,
                                          disulfide_isomers, how_to_check_what_arrived,
                                          acceptance_bar_text, acceptance_checklist,
                                          how_to_make_the_stock,
                                          net_peptide_content, plate_brackets_the_prediction,
                                          racemisation_risk)
    out: List[Dict[str, Any]] = []
    for entry in sequences or []:
        seq, chemistry, mass = _order_molecule(entry)
        if not seq:
            continue
        content = net_peptide_content(seq, mass, counterion=counterion) if mass else {}
        racemisation = racemisation_risk(seq)
        cleavage = cleavage_cocktail(seq)
        markers: List[Dict[str, Any]] = []
        for site in aspartimide_sites(seq):
            markers.append({
                "position": site["position"], "residue": "D", "kind": "aspartimide",
                "label_en": f"{site['motif']} — aspartimide",
                "label_zh": f"{site['motif']} — 天冬氨酰亚胺",
                "severity": "high" if site["tier"] == "singled_out" else "watch",
                # Split deliberately: what to ASK FOR, then what no document will catch. The
                # earlier wording said only the second half, which left a researcher with a
                # warning instead of a request a vendor can act on.
                "detail_en": (f"This motif sits through ~{site['deprotection_cycles_after_it']} "
                              "further deprotection cycles. Ask the vendor for the LC-MS trace "
                              f"and whether there is a peak at M{ASPARTIMIDE_MASS_SHIFT_DA:+.0f} "
                              f"(the aspartimide) or M{PIPERIDIDE_MASS_SHIFT_DA:+.0f} (the "
                              "piperidides). The ring-opened aspartyl peptides are isobaric, so "
                              "for those neither document helps."),
                "detail_zh": (f"这个基序之后还要经历约 {site['deprotection_cycles_after_it']} 次脱保护循环。"
                              f"要向厂家索取 LC-MS 图谱，并问清是否有 M{ASPARTIMIDE_MASS_SHIFT_DA:+.0f}"
                              f"（天冬氨酰亚胺本身）或 M{PIPERIDIDE_MASS_SHIFT_DA:+.0f}"
                              "（哌啶加成物）的峰。开环的天冬氨酰肽与目标肽等质量，那一部分两份文件都挡不住。"),
                "conflicts_with_tryptophan": bool(site.get("dmb_fix_conflicts_with_tryptophan")),
            })
        for index, residue in enumerate(seq, start=1):
            if residue in ("C", "H") and racemisation["fires"]:
                # A C-terminal Cys or His is a different and worse case: it racemises on the
                # FIRST attachment, before a chain exists, and the answer is a resin choice the
                # vendor has to make before starting. This was computed and read by nothing, so
                # the one marker a researcher could have acted on cheaply never appeared.
                at_c_terminus = (index == len(seq)
                                 and racemisation["c_terminal_residue_racemises_on_the_linker"])
                markers.append({
                    "position": index, "residue": residue, "kind": "racemisation",
                    "label_en": (f"{residue} — C-terminal, racemises on the linker"
                                 if at_c_terminus
                                 else f"{residue} — racemises during activation"),
                    "label_zh": (f"{residue} — 在 C 端，连接臂上会消旋"
                                 if at_c_terminus else f"{residue} — 活化时消旋"),
                    "severity": "high" if at_c_terminus else "watch",
                    "detail_en": ("As the C-terminal residue it is esterified to the resin, and "
                                  "that ester racemises under the repeated 20 % piperidine every "
                                  "later residue needs -- so the exposure grows with the chain. "
                                  "Trityl resin does not solve this; it is where the effect is "
                                  "reported. Ask the vendor about the SULFUR protecting group "
                                  "(MBom and Thp are reported lower than Trt) and about avoiding "
                                  "microwave heating, and ask for a chiral-purity statement -- "
                                  f"{acceptance_bar_text('chirality')} is the bar. These are decisions the vendor "
                                  "makes before synthesis starts."
                                  if at_c_terminus else
                                  "Ask for no pre-activation and a chiral-purity statement; "
                                  f"{acceptance_bar_text('chirality')} is the bar."),
                    "detail_zh": ("它在 C 端，是以**酯键**连在树脂上的，而这个酯在后面每加一个残基都要经历的 "
                                  "20% 哌啶里会消旋——链越长，暴露越多。换三苯甲基（trityl）树脂解决不了："
                                  "文献报道的消旋正是在 trityl 树脂上观察到的。要和厂家确认**硫的保护基**"
                                  "（文献中 MBom、Thp 都低于 Trt），并要求不用微波加热，"
                                  f"同时在 CoA 上给手性纯度，验收线是 {acceptance_bar_text('chirality', chinese=True)}。"
                                  "这些都是厂家开工前就要定的事。"
                                  if at_c_terminus else
                                  f"要求不做预活化并在 CoA 上给手性纯度；验收线是 {acceptance_bar_text('chirality', chinese=True)}。"),
                })
            elif residue in ("M", "W") and cleavage["fires"]:
                markers.append({
                    "position": index, "residue": residue, "kind": "oxidation",
                    "label_en": f"{residue} — oxidation-prone at cleavage",
                    "label_zh": f"{residue} — 切割时易氧化",
                    "severity": "watch",
                    "detail_en": f"Scavengers needed: {cleavage['cocktail']}.",
                    "detail_zh": f"切割液需要清除剂：{cleavage['cocktail']}。",
                })
        markers.sort(key=lambda m: (m["position"], m["kind"]))
        disulfide = disulfide_isomers(seq)
        a280 = how_to_check_what_arrived(seq)
        # The step between the vial and the plate, which nothing did for the researcher. Only
        # when there is a mass to convert with and a quantity to dissolve.
        stock = (how_to_make_the_stock(seq, mass, gross_mg, top_ug_per_ml,
                                       counterion=counterion, purity=TYPICAL_PURITY)
                 if mass and gross_mg else None)
        # Whether this plate can read this candidate at all. Keyed on mass and a prediction
        # only -- NOT on gross_mg, which `stock` needs and which five call sites do not pass.
        # The same `mass` the uM figure above already uses, so the two cannot disagree.
        # The five acceptance values the order tells them to demand, with the bar for each.
        # Keyed on mass only: it needs no quantity, unlike `stock`. The peptide fraction is
        # handed over rather than recomputed -- net_peptide_content defaults to TFA while this
        # card is in acetate, and recomputing would put two numbers for one quantity on one
        # screen.
        acceptance = (acceptance_checklist(
            seq, mass,
            peptide_fraction=content.get("theoretical_peptide_fraction"),
            counterion_label=content.get("counterion_label", ""),
            purity=TYPICAL_PURITY) if mass else None)
        predicted = (predicted_mic_um or {}).get(seq)
        bracket = (plate_brackets_the_prediction(predicted, mass, top_ug_per_ml)
                   if mass and isinstance(predicted, (int, float)) else None)
        out.append({
            "sequence": seq,
            "n_terminus": chemistry.get("n_terminus"),
            "c_terminus": chemistry.get("c_terminus"),
            "mass_basis": "Recorded molecular form; neutral average mass without counterions or adducts.",
            "length": len(seq),
            "mass_da": round(mass, 2) if mass else None,
            "stock": stock,
            "plate_bracket": bracket,
            "acceptance": acceptance,
            "basic_sites": basic_sites(seq),
            "counterion": content.get("counterion_label", ""),
            "theoretical_peptide_fraction": content.get("theoretical_peptide_fraction"),
            "peptide_fraction_is_an_upper_bound": bool(content.get("is_an_upper_bound")),
            "a280_usable": a280["a280_usable"],
            "extinction_coefficient_m1cm1": a280["extinction_coefficient_m1cm1"],
            "cysteines": disulfide["cysteines"],
            "possible_disulfide_pairings": disulfide["possible_pairings"],
            # One cysteine pairs with nothing, so the pairing count is 0 -- which reads as
            # "nothing to worry about" when a free thiol is its own liability: it oxidises and
            # dimerises. The interface needs the distinction, not the arithmetic alone.
            "free_thiol": disulfide["free_thiol"],
            "markers": markers,
        })
    return out


def sequence_specific_fields(sequences, *, counterion: str = "acetate") -> List[OrderField]:
    """The rows that are about THESE peptides rather than about peptides in general.

    Every other field on this form is the same for every order. These are not, and they are the
    ones a vendor will not raise unprompted: an Asp-Gly in the sequence, a cysteine that will
    racemise, a peptide with no aromatic residue to measure by absorbance, and a batch whose
    candidates differ enough in charge that weighing them by gross mass ranks their counter-ions.
    """
    from amp.bench.synthesis_risk import (ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE,
                                          ASPARTIMIDE_MASS_SHIFT_DA,
                                          DMB_CONFLICTS_WITH_TRYPTOPHAN,
                                          PIPERIDIDE_MASS_SHIFT_DA, acceptance_bar_text,
                                          aspartimide_sites,
                                          cleavage_cocktail,
                                          gross_weight_favours_the_most_cationic,
                                          how_to_check_what_arrived, net_peptide_content,
                                          racemisation_risk)
    molecules = [_order_molecule(entry) for entry in (sequences or [])]
    clean = [seq for seq, _, _ in molecules]
    clean = [entry for entry in clean if entry]
    if not clean:
        return []
    fields: List[OrderField] = []

    motifs = [(entry, site) for entry in clean for site in aspartimide_sites(entry)]
    racemising = [entry for entry in clean if racemisation_risk(entry)["fires"]]
    cocktails = [entry for entry in clean if cleavage_cocktail(entry)["fires"]]
    if motifs or racemising or cocktails:
        asks_en, asks_zh = [], []
        if motifs:
            # Two strings, not one. A single English `where` was interpolated into both
            # branches, so the Chinese order form read "天冬氨酰亚胺：Asp-G at position 10。"
            # -- the same class of leak as the punctuation that got through earlier, and in the
            # one sentence a researcher would copy into a message to the vendor.
            where = ", ".join(f"{site['motif']} at position {site['position']}"
                              for _, site in motifs[:4])
            where_zh = "、".join(f"第 {site['position']} 位的 {site['motif']}"
                                 for _, site in motifs[:4])
            asks_en.append(
                f"Aspartimide: {where}. Ask for backbone protection on the following residue "
                "(Dmb/Hmb), or an Asp(OMpe) ester, or piperazine/morpholine in place of "
                "piperidine, and ask whether the synthesis is run hot. A >= 95 % HPLC figure "
                "does NOT exclude this: the alpha/beta-aspartyl by-products and their epimers "
                "can co-elute with the product, so ask for the trace and for confirmation that "
                "the beta-isomer was looked for. Two of the by-products DO shift the mass and "
                f"are worth naming: ask whether the LC-MS shows a peak at M{ASPARTIMIDE_MASS_SHIFT_DA:+.0f} "
                f"(the aspartimide) or M{PIPERIDIDE_MASS_SHIFT_DA:+.0f} (the piperidides); only the "
                "ring-opened aspartyl peptides are isobaric. Measured, on one model peptide: morpholine "
                "instead of piperidine gave 1.2 % aspartimide against 9.2 % at room temperature "
                "and 4.3 % against over 70 % at 45 C; Hmb protection gave 90 % target peptide "
                "against 30 %; 5 % formic acid cut it by 90 %"
                + (" NOTE: one of these candidates carries both an Asp-Gly and a tryptophan, and "
                   "the Dmb/Hmb fix is reported to react with tryptophan already in the sequence "
                   "-- tell the vendor about both rather than letting them apply the standard fix"
                   if any(site.get("dmb_fix_conflicts_with_tryptophan") for _, site in motifs)
                   else ""))
            asks_zh.append(
                f"天冬氨酰亚胺：{where_zh}。请要求对其后一个残基做骨架保护（Dmb/Hmb），"
                "或改用 Asp(OMpe) 酯，或用哌嗪／吗啉替代哌啶脱保护，并问清合成是否在升温下进行。"
                "注意 ≥95% 的 HPLC 数字**挡不住**这一项：α/β-天冬氨酰副产物及其差向异构体可能与产物共流出，"
                "其中开环的那几个与目标肽**等质量**，CoA 上的质谱对它们无能为力。"
                "但有两个副产物是**会**改变质量的，值得点名要求："
                f"问清 LC-MS 上有没有 M{ASPARTIMIDE_MASS_SHIFT_DA:+.0f}（天冬氨酰亚胺本身）"
                f"或 M{PIPERIDIDE_MASS_SHIFT_DA:+.0f}（哌啶加成物）的峰。"
                "所以要索取图谱原件，并要求确认是否专门找过 β-异构体。"
                "有实测数据（单一模型肽）：吗啉替代哌啶，室温下天冬氨酰亚胺 1.2% 对 9.2%，"
                "45 °C 下 4.3% 对超过 70%；Hmb 骨架保护把目标肽收率从 30% 提到 90%；"
                "加 5% 甲酸可减少 90%。"
                + ("注意：本批里有候选同时含 Asp-Gly 和色氨酸，而 Dmb/Hmb 这个标准解法据厂商说明会"
                   "与序列中已有的色氨酸反应——要把两件事都告诉供应商，不要让他们直接套用标准做法。"
                   if any(site.get("dmb_fix_conflicts_with_tryptophan") for _, site in motifs)
                   else ""))
        if racemising:
            asks_en.append(
                "Racemisation: this batch contains Cys or His, which racemise during activation. "
                "Ask for no pre-activation, a chiral-purity statement on the certificate, and "
                f"{acceptance_bar_text('chirality')} as the bar")
            asks_zh.append(
                "消旋：本批含 Cys 或 His，它们在活化步骤会消旋。"
                "请要求不做预活化、在 CoA 上给出手性纯度，并以 "
                f"{acceptance_bar_text('chirality', chinese=True)} 作为验收线")
        if cocktails:
            asks_en.append(
                "Cleavage: Met, Trp or Cys are present, so the cleavage cocktail needs "
                "scavengers -- Reagent K (82.5 % TFA / 5 % phenol / 5 % water / 5 % thioanisole "
                "/ 2.5 % ethanedithiol) is the published composition for this residue set")
            asks_zh.append(
                "切割：序列含 Met／Trp／Cys，切割液需要加清除剂——"
                "对应这组残基的已发表配方是 Reagent K"
                "（82.5% TFA／5% 苯酚／5% 水／5% 硫代苯甲醚／2.5% 乙二硫醇）")
        fields.append(OrderField(
            key="sequence_specific_risks",
            field_en="Notes to the vendor, for these sequences",
            field_zh="针对这几条序列给供应商的备注",
            value_en=" | ".join(asks_en),
            value_zh=" | ".join(asks_zh),
            why_en="These are readable from the sequence before the order is placed, and a vendor "
                   "will not raise them unprompted -- the certificate of analysis arrives weeks "
                   "later and a researcher cannot tell an aspartimide by-product from a low yield.",
            why_zh="这些都能在下单前从序列读出来，而供应商不会主动提——"
                   "CoA 要几周后才到，而研究者分不清天冬氨酰亚胺副产物和产率偏低。",
            cost_en=("An unflagged difficult motif comes back as a low yield, a re-synthesis charge, "
                     "or a peptide that passes a purity specification while carrying a by-product "
                     "the certificate does not rule out -- the RING-OPENED aspartimide products are "
                     "ISOBARIC with the target, so for those the mass spectrum matches too. The "
                     "aspartimide itself and the piperidides do shift the mass, which is why the "
                     "value of this very row says to ask for the LC-MS trace by name. And it is not only a yield "
                     "loss: " + ASPARTIMIDE_CAN_BE_THE_ACTIVE_ONE),
            cost_zh=("没有提前标出来的难合成位点，最后表现为产率低、加收重做费用，"
                     "或者一条通过了纯度标准、却带着 CoA 排除不掉的副产物的肽——"
                     "**开环**的天冬氨酰亚胺产物与目标肽**等质量**，这一部分质谱也对得上；"
                     "但天冬氨酰亚胺本身和哌啶加成物是会改变质量的，所以这一栏的「填什么」才要专门索取 LC-MS 图谱。"
                     "而且这不只是产率损失：有报道称含天冬氨酰亚胺的那条序列**活性比线性的更强**"
                     "（Cebrian、Domingo、Reig，J Pept Res 62:238-244, 2003），"
                     "也就是说测出来的活性可能属于另一个分子。"),
            reference=("Kong et al., ChemBioChem 26:e202500490 (2025) on Asp-X aspartimide; "
                       "Han et al., J Org Chem 62:4307-4312 (1997) and Hibino & Nishiuchi (2014) "
                       "on Cys/His racemisation; King, Fields & Fields, Int J Pept Protein Res "
                       "36:255-266 (1990) for Reagent K"),
            computed_from_en="the one-letter sequences of this batch",
            computed_from_zh="本批候选的单字母序列"))

    checks = [(entry, how_to_check_what_arrived(entry)) for entry in clean]
    blind = [entry for entry, check in checks if not check["a280_usable"]]
    if blind:
        fields.append(OrderField(
            key="concentration_basis",
            field_en="How the concentration will be established",
            field_zh="浓度以什么为准",
            value_en=(f"{len(blind)} of {len(clean)} of these sequences have no Trp and no Tyr, so "
                      "A280 cannot be used on them at all. Ask for a measured net peptide content "
                      "(quantitative amino-acid analysis) on the certificate, and state in the "
                      "methods which basis the concentrations are on"),
            value_zh=(f"这 {len(clean)} 条里有 {len(blind)} 条不含 Trp 也不含 Tyr，"
                      "对它们来说 A280 根本用不了。请在 CoA 上索取实测净肽含量（定量氨基酸分析），"
                      "并在方法部分写明浓度是以什么为基准的"),
            why_en="A280 needs an aromatic residue. Many antimicrobial peptides are Lys/Arg/Leu-rich "
                   "with none, and a researcher who planned to verify the vial by absorbance finds "
                   "that out after buying instrument time.",
            why_zh="A280 需要芳香残基。很多抗菌肽富含 Lys／Arg／Leu、一个芳香残基都没有，"
                   "打算用吸光度核对瓶内含量的人，往往是买了机时之后才发现。",
            cost_en="Without a measured net peptide content and without A280, the only basis left is "
                    "gross weight -- which is the error this form exists to prevent.",
            cost_zh="既没有实测净肽含量、又用不了 A280，剩下的唯一基准就是毛重——"
                    "而这正是本表要防的那个错误。",
            reference="Pace et al., Protein Sci 4:2411-2423 (1995) for the Trp/Tyr/cystine "
                      "contributions to A280",
            computed_from_en="Trp and Tyr counts per sequence",
            computed_from_zh="每条序列的 Trp 与 Tyr 计数"))

    batch = []
    for entry, _, mass in molecules:
        if mass:
            batch.append({"sequence": entry, "mass_da": float(mass)})
    bias = gross_weight_favours_the_most_cationic(batch, counterion=counterion)
    if bias.get("fires"):
        percent = bias["relative_overdose_percent"]
        fields.append(OrderField(
            key="comparability_across_candidates",
            field_en="Why gross weight is not a shared error across this batch",
            field_zh="为什么毛重带来的误差在本批里不是共模误差",
            value_en=(f"Request a measured net peptide content for EACH candidate. Across this batch "
                      f"the theoretical peptide fraction spans {percent:g} %, because every basic "
                      "residue brings a counter-ion with it"),
            value_zh=(f"请为**每一条**候选索取实测净肽含量。本批候选的理论净肽含量跨度达 {percent:g}%，"
                      "原因是每一个碱性残基都会带一个反离子一起称进去"),
            why_en="Counter-ion mass scales with charge, so the most cationic candidate has the least "
                   "peptide per milligram. Weigh the batch by gross mass and that candidate is dosed "
                   "lowest, so its MIC reads lowest -- and it wins the comparison partly on "
                   "counter-ion mass. Antimicrobial-peptide design rewards net charge, so this bias "
                   "points the same way as the prediction and will not look like an artefact.",
            why_zh="反离子质量随电荷增加，所以越阳离子的候选，每毫克里的肽越少。"
                   "按毛重称这一批，那条候选实际加的药量最低，于是它的 MIC 读数最低——"
                   "它赢下这场比较，有一部分是靠反离子的质量赢的。"
                   "而抗菌肽设计本来就奖励净电荷，所以这个偏倚和预测方向一致，不会看起来像人为假象。",
            cost_en="The candidate the model ranked first is the candidate most over-credited on the "
                    "plate, so the wet-lab result appears to confirm the model for a reason that has "
                    "nothing to do with the peptide.",
            cost_zh="模型排第一的那条，正是在板上被高估最多的那条，"
                    "于是湿实验结果看起来验证了模型，而原因与肽本身无关。",
            reference=("Arithmetic from charge stoichiometry; measured net peptide content for "
                       "cationic AMPs in Sikora et al., Amino Acids 50:609-619 (2018), and TFA in "
                       "excess of stoichiometry in Erckes et al., Pharmaceuticals 18:1163 (2025)"),
            computed_from_en="basic-site counts and molecular weights of this batch",
            computed_from_zh="本批候选的碱性位点数与分子量"))
    return fields


def synthesis_order(candidate_count: int = 1, top_concentration_ug_per_ml: float = 128.0,
                    stock_ml: float = 1.0, replicates: int = 3,
                    termini: str = "free", length=None, cysteines=None,
                    researcher_said: str = "", decided_route: str = "",
                    sequences=None, organisms: int = 1, haemolysis: bool = False,
                    cytotoxicity: bool = False, predicted_mic_um=None) -> SynthesisOrderSpec:
    """The order form for a first antibacterial screen, filled in."""
    deferred = quantity_is_deferred(researcher_said)
    arms = assay_arms(top_concentration_ug_per_ml, stock_ml, replicates,
                      organisms=organisms, haemolysis=haemolysis)
    gross = _quantity(None, top_concentration_ug_per_ml, stock_ml, replicates,
                      organisms=organisms, haemolysis=haemolysis)
    # What the WELLS consume, as distinct from what has to be weighed and dissolved. These two
    # numbers landed in the same saved report seven lines apart and about thirty-fold apart,
    # with nothing saying they answer different questions, so a researcher could not tell which
    # to trust. Imported rather than re-derived: material_and_approval owns the CLSI M07 well
    # arithmetic and two copies of it would drift. Local import -- that module imports from this
    # one, so a module-level import would be circular.
    from amp.bench.material_and_approval import material_for_the_plan
    consumed = material_for_the_plan(isolates=max(int(organisms or 1), 1), replicates=replicates,
                                     top_ug_per_ml=top_concentration_ug_per_ml)
    consumed_mg = consumed.get("in_vitro_mg")
    # What the haemolysis arm would add, priced so the researcher can decide rather than being
    # given one number and a warning. Zero once it is already included.
    haemolysis_increment_mg = 0.0
    if not haemolysis and gross:
        with_arm = _quantity(None, top_concentration_ug_per_ml, stock_ml, replicates,
                             organisms=organisms, haemolysis=True)
        haemolysis_increment_mg = round((with_arm or 0.0) - gross, 1)
    # What one more strain costs, on the arm this figure does cover.
    per_organism_mg = 0.0
    if gross:
        one_more = _quantity(None, top_concentration_ug_per_ml, stock_ml, replicates,
                             organisms=max(int(organisms or 1), 1) + 1, haemolysis=haemolysis)
        per_organism_mg = round((one_more or 0.0) - gross, 1)
    route = recommended_route(length=length, cysteines=cysteines,
                              quantity_mg=None if deferred else (gross or 0) * max(candidate_count, 1),
                              decided=decided_route or None)
    # A stated inability to purify used to have nowhere to go: this function took no argument for
    # it and the purity line is a fixed grade, so a researcher who opened with "没有制备 HPLC，
    # 所以只能是粗品" got a form asking for >= 95 % with no acknowledgement either way.
    stated = no_in_house_purification(researcher_said)
    amide_asked_for = amidation_the_researcher_asked_for(researcher_said)
    forms = []
    for entry in sequences or []:
        seq, chemistry, _ = _order_molecule(entry)
        if not seq:
            continue
        label = str(entry.get("candidate_id") or seq) if isinstance(entry, dict) else seq
        forms.append(label + ": N " + str(chemistry["n_terminus"]) + ", C " + str(chemistry["c_terminus"]))
    asked_for = quantity_the_researcher_named(researcher_said)
    capability = purity_is_the_vendors_job(stated, chinese=True) if stated else {}
    fields = [
        OrderField(
            key="purity",
            field_en="Purity", field_zh="纯度",
            value_en="≥ 95 % by analytical RP-HPLC",
            value_zh="≥ 95%（分析型 RP-HPLC）",
            why_en="The standard grade for quantitative biological work; below it the remaining "
                   "fraction is unidentified and can be active or toxic on its own.",
            why_zh=("定量生物学实验的常规等级；低于这个纯度，剩下那部分是什么不知道，它本身可能有活性或有毒性。"
                    + ("你提到没有自主纯化能力——这一栏仍然填 ≥95%，因为纯化是合成公司做的，不是你们做的。"
                       if capability else "")),
            cost_en="A crude or desalted peptide can give an MIC that belongs to a deletion sequence "
                    "or a synthesis by-product rather than to the sequence you designed.",
            cost_zh="粗品或仅脱盐的肽，测出来的 MIC 可能属于缺失序列或合成副产物，而不是你设计的那条序列。",
            reference="Declared: >= 95 % is the routine research grade, an industry convention rather "
                      "than a literature finding (a first GMP batch is typically specified tighter). "
                      "What IS a literature finding is that this grade does not protect against one "
                      "specific by-product: the beta-aspartyl peptide and its epimers form in about a "
                      "3:1 ratio against the ALPHA-ASPARTYL product and are difficult to separate, so "
                      "an Asp-X sequence can meet 95 % and still carry it -- Kong et al., ChemBioChem "
                      "26(18):e202500490 (2025), DOI 10.1002/cbic.202500490. Three of the "
                      "by-products are isobaric with the target and no purity figure or mass "
                      "excludes those; the aspartimide itself and the piperidides DO shift the "
                      "mass, and the sequence-specific vendor notes say which peaks to ask for "
                      "by name. Named rather than pointed at: this said \"the termini row "
                      "below\", which is the wrong row -- the termini row says nothing about "
                      "LC-MS -- and a position stops being true the moment the form is "
                      "reordered"),
        OrderField(
            key="salt_form",
            field_en="Salt form / counter-ion", field_zh="盐型 / 反离子",
            value_en="Acetate salt, with TFA removed and the residual TFA QUANTIFIED on the certificate "
                     "of analysis -- and the same salt form for every candidate in the comparison",
            value_zh="醋酸盐（acetate salt），要求去除 TFA 并在 CoA 上给出**残留 TFA 实测值** —— "
                     "而且同一批比较的所有候选用同一种盐型",
            why_en="Peptides come off preparative HPLC as trifluoroacetate salts, and residual TFA has "
                   "been reported to affect antimicrobial susceptibility and cytotoxicity readings. "
                   "Acetate is the routine counter-ion for biological assays. Holding it constant "
                   "matters just as much: counter-ion effects on activity are peptide-specific and do "
                   "not follow a consistent pattern, so two candidates in different salt forms are not "
                   "comparable to each other.",
            why_zh="肽经制备型 HPLC 纯化后是三氟乙酸盐，已有报道残留 TFA 会影响抗菌敏感性与细胞毒性读数。"
                   "醋酸盐是生物学实验的常规反离子。保持一致同样重要：反离子对活性的影响因肽而异、没有统一规律，"
                   "所以盐型不同的两条候选之间不可比。",
            cost_en="A TFA salt can depress bacterial growth on its own, which reads as peptide activity. "
                    "Mixed salt forms across a batch make a ranking that is partly a ranking of counter-ions. "
                    "Note as well that acetate itself has been reported to contribute to hemolysis, so the "
                    "salt form belongs in the methods section either way. On price: LifeTein's FAQ states that salt "
                    "conversion incurs 20-30 % higher costs due to peptide loss during purification "
                    "and additional reagents, in its own words -- a vendor price list, not a "
                    "general fact. And the other side of it, in the vendors' own words: for most "
                    "assays "
                    "the peptide is diluted far enough that residual TFA causes no problem and removal is "
                    "rarely necessary. Antimicrobial susceptibility is one of the reported exceptions, "
                    "which is why it is specified here -- not a charge to add to every order.",
            cost_zh="TFA 盐本身可能压低细菌生长，这会被读成肽的活性。同一批里盐型混用，排出来的名次有一部分是反离子的名次。"
                    "另外也有报道醋酸盐本身会增加溶血，所以无论如何盐型都要写进方法部分。"
                    "价钱上：LifeTein 的 FAQ 写的是换盐服务「因纯化损耗和额外试剂，成本高 20–30%」——这是厂商报价，不是普适事实。"
                    "另一面也要说清楚——合成公司自己的说法是，多数实验把肽稀释之后 TFA 浓度已经低到不成问题，"
                    "换盐「很少是必要的」。抗菌敏感性正是有报道的那个例外，所以这一批要换；"
                    "不要把它当成每一次订肽都得加的钱。",
            reference="Sikora, Greber, Kamysz et al., Counter-ion effect on antistaphylococcal activity "
                      "and cytotoxicity of selected antimicrobial peptides, Amino Acids 50:609-619 (2018, "
                      "online 2017), DOI 10.1007/s00726-017-2536-9 -- five AMPs as acetate, hydrochloride "
                      "and trifluoroacetate, where the salt form mattered but not in a consistent "
                      "direction. Roux, Zekri, Rousseau, Paternostre, Cintrat & Fay, Elimination and "
                      "exchange of trifluoroacetate counter-ion from cationic peptides, J Pept Sci "
                      "14:354-359 (2008), DOI 10.1002/psc.951. Greber et al., Front Microbiol 8:123 "
                      "(2017) found no significant TFA effect for cationic LIPOpeptides, which is why "
                      "this field says the effect is peptide-specific rather than general"),
        OrderField(
            key="net_peptide_content",
            field_en="Net peptide content", field_zh="净肽含量",
            value_en="Request the measured net peptide content (amino-acid analysis) on the certificate "
                     "of analysis -- do not accept gross weight alone",
            value_zh="要求在 CoA 上给出实测净肽含量（氨基酸分析法），不要只接受毛重",
            why_en="Actual peptide = gross weight x net peptide content x HPLC purity. The rest is "
                   "counter-ions and bound water. For a multiply charged cationic peptide delivered as "
                   "a TFA salt the non-peptide fraction is measured at 25-40 % (Sikora et al. 2018, "
                   "five AMPs), and TFA alone was measured at 33.3 +/- 0.8 % of the salt by HPLC-ELSD "
                   "(Erckes et al. 2025) -- that paper also found synthetic peptides carry MORE TFA "
                   "than their charge stoichiometry predicts, so arithmetic from the charge is an upper "
                   "bound on the peptide fraction. GenScript's own service page states a wider range "
                   "for TFA, 10-45 %, which is vendor documentation rather than a measurement; the "
                   "45 % end has no independent corroboration this audit could find.",
            why_zh="实际肽量 = 毛重 × 净肽含量 × HPLC 纯度。剩下的是反离子和结合水。"
                   "对以 TFA 盐交付的多电荷阳离子肽，非肽部分的实测值是 25–40%（Sikora 等 2018，五条 AMP），"
                   "其中单 TFA 一项用 HPLC-ELSD 测得占盐重 33.3 ± 0.8%（Erckes 等 2025）；"
                   "该文同时发现合成肽携带的 TFA **超过**其电荷化学计量，"
                   "所以从电荷算出来的净肽含量是**上界**。"
                   "GenScript 的服务页面给的范围更宽（TFA 占 10–45%），那是厂商说法而非实测，"
                   "而且 45% 这个上界本次审计找不到任何独立佐证。",
            cost_en="Weighing by gross mass overstates every concentration on the plate, so the MIC comes "
                    "out lower than it is -- by up to about two-fold -- and nothing on the plate shows it. "
                    "This is the most common way a first MIC is quietly wrong.",
            cost_zh="按毛重称量会高估板上每一个浓度，于是 MIC 测出来偏低——最多可差约两倍——而板子上看不出任何异常。"
                    "这是第一次测 MIC 最常见的、无声出错的方式。",
            reference="Sikora et al., Amino Acids 50:609-619 (2018), DOI 10.1007/s00726-017-2536-9: "
                      "0.60-0.75 mg peptide per mg of lyophilised salt across five cationic AMPs, by "
                      "a relative A214 method the authors state cannot give an absolute content. "
                      "Erckes et al., Pharmaceuticals 18:1163 (2025), DOI 10.3390/ph18081163: TFA at "
                      "0.333 +/- 0.008 mg per mg of peptide salt by HPLC-ELSD, in excess of charge "
                      "stoichiometry. The 10-45 % range is GenScript's service page -- vendor "
                      "documentation, and its 45 % end has no independent corroboration found"),
        OrderField(
            key="termini",
            field_en="N-terminal / C-terminal modification", field_zh="末端修饰（封端）",
            value_en=("; ".join(forms) if forms else
                      "C-terminal amide requested; record the molecular form and evaluate it before ordering"
                      if amide_asked_for else
                      ("None: free N-terminus, free C-terminus" if termini == "free"
                       else "As specified in the design")),
            value_zh=("；".join(forms) if forms else
                      "已提出 C 端酰胺化；订购前需记录分子形式并重新评估"
                      if amide_asked_for else
                      ("不封端：N 端游离、C 端游离" if termini == "free" else "按设计中写明的方式")),
            why_en="Mass, charge and pI must describe the recorded molecular form. Amidation changes the mass and terminal charge; sequence-only activity models do not establish its effects.",
            why_zh="质量、电荷和 pI 必须对应记录的分子形式。酰胺化改变质量与末端电荷，序列模型不能证明其活性变化。",
            cost_en="Capping is not a finishing touch: amidation raises net charge, and both amidation and "
                    "acetylation change activity and protease resistance in a sequence-dependent direction. "
                    "A change requires a matching molecular-form evaluation before ordering.",
            cost_zh="封端不是收尾装饰：酰胺化会提高净电荷，而酰胺化和乙酰化对活性、蛋白酶耐受性的影响都随序列而变。"
                    "封了之后，这批肽和它自己的计算结果就对不上了。",
            reference="Declared calculation basis: the order uses the selected candidates' recorded chemistry and neutral average mass. The chemistry-aware evaluation applies supported terminal groups. Unspecified termini default to free termini; unresolved modifications require separate verification. Neither a formula nor a sequence-only prediction validates biological activity."),
        OrderField(
            key="qc_documents",
            field_en="QC documents", field_zh="质检文件",
            value_en="Certificate of analysis with the mass-spectrometry result and the analytical HPLC trace",
            value_zh="CoA，附质谱结果和分析型 HPLC 图谱",
            why_en="Mass spectrometry confirms it is the sequence you ordered; the HPLC trace shows what "
                   "the stated purity is purity of.",
            why_zh="质谱确认拿到的就是你订的那条序列；HPLC 图谱说明所谓的纯度到底是什么的纯度。",
            cost_en="Without them an unexpected result cannot be separated into 'the peptide is inactive' "
                    "and 'this is not the peptide I designed', and that question cannot be answered later "
                    "from a vial of powder.",
            cost_zh="没有这两样，拿到意外结果时分不清是「这条肽没活性」还是「拿到的根本不是我设计的那条肽」，"
                    "而这个问题事后对着一瓶粉末是回答不了的。",
            reference="Declared for the MS and HPLC items, which are standard certificate contents. "
                      "For the residual-counter-ion figure there are validated methods to ask for by "
                      "name: 19F NMR and HPLC-ELSD, both validated under ICH Q2(R2), with FT-IR "
                      "suitable only for qualitative confirmation -- Erckes et al., Pharmaceuticals "
                      "18:1163 (2025), DOI 10.3390/ph18081163"),
        OrderField(
            key="quantity",
            field_en="Quantity", field_zh="订购量",
            value_en=((f"About {gross:g} mg gross per candidate"
                       + (f" -- {round(gross * candidate_count, 1):g} mg for {candidate_count} candidates"
                          if candidate_count > 1 else "")
                       + _against_what_they_said(gross, asked_for, candidate_count, chinese=False))
                      if gross else "Sized from the top assay concentration"),
            value_zh=((f"每条候选约 {gross:g} mg（毛重）"
                       + (f"，{candidate_count} 条合计约 {round(gross * candidate_count, 1):g} mg"
                          if candidate_count > 1 else "")
                       + _against_what_they_said(gross, asked_for, candidate_count, chinese=True))
                      if gross else "按板上最高浓度反推"),
            why_en=("Sized from the plate rather than from habit, and grossed up by the two factors the form "
                    "does not ask about."
                    + (f" The wells themselves only consume about {consumed_mg:g} mg -- that figure is "
                       "correct and it is NOT what to order, because you cannot accurately weigh a "
                       "fraction of a milligram and you cannot pipette a stock you did not make. What "
                       "has to be weighed and dissolved is what sets the order."
                       if consumed_mg else "")),
            why_zh=("按板子反推，而不是凭习惯；并按表单没问的那两个系数放大。"
                    + (f" 孔里真正消耗的只有大约 {consumed_mg:g} mg——这个数是对的，但**不是**该订的量："
                       "亚毫克级称不准，而没配出来的母液也没法移液。决定订购量的是要称、要溶的那一份。"
                       if consumed_mg else "")),
            cost_en="Ordering the smallest listed quantity is the usual economy and the usual reason a repeat "
                    "or a hemolysis control cannot be run without reordering, which costs far more than the "
                    "extra milligrams.",
            cost_zh="图便宜订最小规格，是最常见的省钱方式，也是最常见的"
                    "想补一次重复或做一次溶血对照却发现不够、只能重新下单的原因——重订的花费远超那几毫克。",
            computed_from_en=((" + ".join(
                f"{arm['name_en']} at {arm['top_ug_per_ml']:g} ug/mL ({arm['net_mg']:.2f} mg)"
                for arm in arms)
                + f", each as a 10x stock of {stock_ml:g} mL x {replicates} replicate sets, "
                f"divided by a net peptide content of {TYPICAL_NET_PEPTIDE_CONTENT:g} and a "
                f"purity of {TYPICAL_PURITY:g}."
                + _arms_not_covered(haemolysis, cytotoxicity, chinese=False,
                                    haemolysis_adds_mg=haemolysis_increment_mg,
                                    per_organism_mg=per_organism_mg, organisms=organisms))
                if gross else ""),
            computed_from_zh=((" + ".join(
                f"{arm['name_zh']}（最高 {arm['top_ug_per_ml']:g} µg/mL，{arm['net_mg']:.2f} mg）"
                for arm in arms)
                + f"，各按 10 倍母液 {stock_ml:g} mL × {replicates} 组重复，"
                f"再除以净肽含量 {TYPICAL_NET_PEPTIDE_CONTENT:g} 和纯度 {TYPICAL_PURITY:g}。"
                + _arms_not_covered(haemolysis, cytotoxicity, chinese=True,
                                    haemolysis_adds_mg=haemolysis_increment_mg,
                                    per_organism_mg=per_organism_mg, organisms=organisms))
                if gross else ""),
            reference=("Declared: this is arithmetic, not a literature value. The net-content divisor "
                       f"of {TYPICAL_NET_PEPTIDE_CONTENT:g} is the conservative end of the range "
                       "measured for cationic AMPs -- see the net peptide content field for the "
                       "sources -- because over-ordering is the cheaper error here. One input is "
                       f"NOT declared but measured: the {HAEMOLYSIS_TOP_UG_PER_ML:g} ug/mL top "
                       "well for the haemolysis arm is " + HAEMOLYSIS_TOP_REFERENCE)),
        OrderField(
            key="lead_time",
            field_en="Lead time, and whether this is a difficult synthesis",
            field_zh="交付周期，以及这几条是不是难合成序列",
            value_en="Ask for the quoted lead time per candidate and whether any is flagged as a difficult "
                     "synthesis before the order goes in, not after",
            value_zh="下单前就问清每条候选的报价周期，以及有没有哪条被判为难合成序列——不要等下单后才知道",
            why_en="Routine synthesis of a short peptide is quoted at about 2-3 weeks; a difficult sequence "
                   "or a high purification grade can run to about 6 weeks. On-resin aggregation is what makes "
                   "a chain difficult to assemble, and it tracks COMPOSITION rather than order -- shuffling a "
                   "sequence leaves it essentially unchanged -- with the beta-branched aliphatics (Ile, Val) "
                   "and Ser/Thr promoting it while Phe, Tyr and Arg are among the residues that reduce it "
                   "most. So the cationic, amphipathic character that makes an antimicrobial peptide work is "
                   "not itself the synthetic liability; for an AMP the sequence-readable liabilities are "
                   "aspartimide at Asp-X and racemisation at Cys and His, both listed separately on this form.",
            why_zh="短肽常规合成的报价周期大约 2–3 周；难合成序列或更高纯度等级可以拖到 6 周左右。"
                   "让链难以组装的是树脂上的聚集，而聚集取决于**组成**而不是顺序——把序列打乱，聚集几乎不变——"
                   "促进聚集的是 β-分支脂肪族残基（Ile、Val）和 Ser/Thr，而 Phe、Tyr、Arg 恰恰是最能降低聚集的几种。"
                   "所以让抗菌肽起作用的那种阳离子两亲性，本身并不是合成上的负担；"
                   "对 AMP 来说真正能从序列读出来的风险是 Asp-X 的天冬氨酰亚胺和 Cys/His 的消旋，"
                   "这两项在本表里各自单列。",
            cost_en="A batch ordered on the assumption of three weeks, with one candidate quietly taking six, "
                    "arrives split: the comparison is then run in two halves on different days, which is the "
                    "one thing a within-batch comparison cannot absorb. Ask for the flag up front and either "
                    "wait for the whole set or drop that candidate deliberately.",
            cost_zh="按三周排期订下去、其中一条悄悄做了六周，这批就会分两次到货：同一组比较被拆成两个日期跑，"
                    "而这恰恰是批内比较最扛不住的一件事。事先问清楚，然后要么等齐，要么明确地把那一条去掉。",
            reference="Lead times are vendor-stated turnaround, not a literature finding. On aggregation: "
                      "shuffling a sequence left its aggregation essentially unchanged (58.0 +/- 3.5 % "
                      "against 57.7 +/- 3.3 %, 19 of 20 shuffled aggregating peptides still aggregating), "
                      "and the composition effects are measured per residue -- Tamas et al. (2026)"),
        OrderField(
            key="format",
            field_en="Format and storage", field_zh="形态与保存",
            value_en="Lyophilised powder, shipped at ambient, stored at -20 °C desiccated; weigh and dissolve "
                     "once, then freeze single-use aliquots",
            value_zh="冻干粉，常温运输，到货后 -20 °C 干燥保存；称量溶解一次，之后分装成一次性用量冻存",
            why_en="A cationic peptide adsorbs to surfaces and is lost over repeated freeze-thaw, and every "
                   "loss reads as reduced activity.",
            why_zh="阳离子肽会吸附在器壁上，反复冻融会损失，而任何损失都会被读成活性下降。",
            cost_en="A stock thawed for every plate drifts downward in concentration across the experiment, "
                    "so later plates give higher MICs than earlier ones for no biological reason.",
            cost_zh="每次上板都化冻同一管母液，浓度会随实验推进逐步下降，于是后面的板子 MIC 比前面高，而这不是生物学原因。",
            reference="Declared: lyophilised storage at -20 C desiccated and single-use aliquots are "
                      "standard handling practice rather than a literature finding. The specific "
                      "quantity to ask a vendor for IS sourced: residual counter-ion should be "
                      "quantified, by 19F NMR or HPLC-ELSD -- Erckes et al., Pharmaceuticals "
                      "18:1163 (2025), DOI 10.3390/ph18081163, which also reports that a single "
                      "lyophilisation cycle from 10 mM HCl took TFA below 1 % by weight"),
    ]
    # The rows that are about these particular peptides, appended only when sequences were
    # passed. Everything above is the same for every order; these are not, and they are the ones
    # a vendor will not raise unprompted.
    if deferred:
        # A proposed assay budget must not override an explicit decision to leave scale open.
        fields = [entry if entry.key != "quantity" else OrderField(
            key="quantity", field_en="Quantity", field_zh="订购量",
            value_en="Unset — researcher left quantities open",
            value_zh="未定——研究者选择暂不确定数量",
            why_en="Agree the intended scale and assay plan before calculating material quantities. "
                   "Stock volumes and assay ranges are also left unset.",
            why_zh="先确定规模和测定计划，再计算物料数量；母液体积和测定范围也暂不设置。",
            cost_en="A default screening budget would appear to be an agreed order quantity.",
            cost_zh="默认筛选预算会被误认为已确认的订购量。",
            reference="Researcher's explicit quantity decision") for entry in fields]
    fields.extend(sequence_specific_fields(sequences))
    # Ordered once, here, so the panel and the saved report cannot disagree about it. The count
    # in the headline is a count and does not move.
    fields = order_the_form(fields)
    annotations = sequence_annotations(sequences, gross_mg=0.0 if deferred else gross or 0.0,
                                       top_ug_per_ml=top_concentration_ug_per_ml,
                                       predicted_mic_um=None if deferred else predicted_mic_um)
    # Filled in above rather than left in the surrounding prose, because a value a researcher
    # cannot type into a dropdown is not an answer.
    return SynthesisOrderSpec(
        route=route,
        purity_capability=capability,
        candidates=annotations,
        fields=fields,
        quantity_deferred=deferred,
        headline_en=("Draft synthesis specifications for review. Quantities, stock volumes and assay "
                     "ranges remain unset by the researcher's choice." if deferred else
                     f"{len(fields)} fields on a synthesis order form, filled in for a first antibacterial "
                     "screen. Two of them -- net peptide content and the certificate of analysis -- are "
                     "usually not asked about and decide whether the MIC means anything."),
        headline_zh=("供审核的合成规格草稿。按研究者的选择，数量、母液体积和测定范围仍未确定。" if deferred else
                     f"合成订购表上的 {len(fields)} 项，按第一轮抗菌筛选填好。其中两项——净肽含量和 CoA——"
                     "通常没人问，而它们决定这次 MIC 有没有意义。"))


# The assignment, not the mention. A document that already carries the correction contains 粗品
# inside the list of grades a vendor offers, and matching that would make this fire on its own
# output. So: a purity field whose value is crude, with no purity grade beside it.
_CRUDE_ASSIGNED = re.compile(
    r"(?:纯度|purity)[^\n|]{0,20}[|：:]\s*\**\s*(?:粗品|crude)"
    r"|按\s*粗品\s*(?:路线|等级|纯度)?\s*(?:下单|订|采购)"
    r"|(?:order|ordering)\s+(?:it\s+)?(?:as\s+)?crude\b", re.IGNORECASE)
# Both languages, because the block this guards is written in both. The sentinel was the
# Chinese substring alone, so an English order never looked corrected: saving it three times
# appended the same 1123-character warning three times, each one telling the researcher again
# that the purity line is wrong. The Chinese path stopped after one, which is what made it
# look like a working guard. Either marker counts, so a document written in one language and
# re-saved after a language switch is not corrected twice either.
_ALREADY_CORRECTED = ("纯化是合成公司", "purity line on this order is wrong")


def crude_written_into_an_order(content, researcher_said, chinese=True):
    """A saved order that assigns crude purity because the lab has no HPLC of its own.

    The tool handed the model "≥ 95 %（分析型 RP-HPLC）" together with the reason a lab without a
    preparative HPLC can still order it, and the document it then wrote by hand read
    "| 纯度 | 粗品 | 按粗品路线下单 |". A correct tool result is not enough, because nothing makes
    the model use it: the deliverable a researcher forwards to a synthesis company is the saved
    document, so the check belongs where the document is saved.

    Same shape as the assay table's contradiction check: read what was written, compare it with
    what the generated spec says, and say which one to follow.
    """
    text = str(content or "")
    if not text.strip() or any(marker in text for marker in _ALREADY_CORRECTED):
        return None
    if not _CRUDE_ASSIGNED.search(text):
        return None
    stated = no_in_house_purification(researcher_said)
    amide_asked_for = amidation_the_researcher_asked_for(researcher_said)
    if not stated:
        return None
    capability = purity_is_the_vendors_job(stated, chinese=chinese)
    heading = ("\n\n> **这份单子上的纯度要改。**" if chinese
               else "\n\n> **The purity line on this order is wrong.** ")
    body = (capability["the_consequence_is_not"] + capability["why_it_matters"]
            if chinese else
            capability["the_consequence_is_not"] + " " + capability["why_it_matters"])
    tail = (("以 " + PURITY_GRADES[4] + " 下单，而不是粗品；"
             + capability["what_your_equipment_does_limit"])
            if chinese else
            ("Order at " + PURITY_GRADES[4] + ", not crude. "
             + capability["what_your_equipment_does_limit"]))
    return {"notice": heading + body + tail + "\n",
            "grade_to_order": PURITY_GRADES[4], "stated": stated,
            "basis": "The order as written assigns crude purity; the generated order spec asks for "
                     "95 % and the reason given for crude does not hold."}
