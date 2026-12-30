"""The Chinese for every English sentence the server writes into a deliverable.

A Chinese thread produced a Chinese report with 40 English fragments left in it, and they
were not the decorative ones. They were the evidence-gap lines, the residue-review
signals, the source footnotes and the display label on every predicted endpoint -- the
sentences that say "this is not a measurement", "this evidence is missing", "this number
describes the published study and not your project". A reader who skips the English skips
exactly the part that stops the report being read as a result.

The strings are here rather than beside the code that writes them because they have more
than one reader. `studio.reports` composes them into the document; the research panel
renders several of the same ones from the saved payload. A pair that lives next to one
consumer gets fixed for that consumer only, which is how the chat path came to be
translated while the report path was not.

`localise(text)` rewrites a composed English document, longest phrase first so that a
phrase contained in a longer one cannot claim it. `tests/ops` asserts that every English
key still occurs somewhere in the backend, so a phrase that is reworded in the code shows
up as a dead entry rather than as silent English in the next report.

Numbers, identifiers and model names are never in here. A value that varies is formatted
at the site that knows it; only fixed prose is translated by table.
"""
from __future__ import annotations

import re

# Candidate dossier: critical_warnings and wetlab_evidence_gaps.
# backend/amp/analysis/candidate_evidence_dossier.py
EVIDENCE_GAPS = {
    "Chemistry definition incomplete; chemistry-dependent metrics stay UNKNOWN with not-computed status.":
        "化学状态定义不完整；依赖化学状态的指标保持 UNKNOWN，状态为未计算。",
    "Hard-block review flags are present.":
        "存在硬性阻断的审查标记。",
    "Rule/model review flags are present.":
        "存在规则或模型给出的审查标记。",
    "Salt robustness remains an evidence gap.":
        "盐条件下的稳健性仍是证据缺项。",
    "Model disagreement is high for at least one safety-related task.":
        "至少一个安全相关任务上，模型之间分歧很大。",
    "Specific gram-negative organism and assay context are not locked.":
        "具体的革兰氏阴性菌种和测定条件尚未确定。",
    "Measured hemolysis or cytotoxicity evidence is not attached to this candidate.":
        "这条候选没有附带实测的溶血或细胞毒性证据。",
    "Salt-condition activity is not validated by this evaluation.":
        "本次评估没有验证盐条件下的活性。",
    "Formulation compatibility remains a context review, not performance evidence.":
        "制剂相容性只是环境审阅，不是性能证据。",
    "Resolve model disagreement with measured safety evidence before shortlist confidence is raised.":
        "在提高入选信心之前，先用实测安全性证据解决模型分歧。",
}

# Heuristic residue-review signals: the label and the reason, as one pair each.
# backend/amp/analysis/candidate_evidence_dossier.py, build_heuristic_risks
RESIDUE_REVIEW = {
    "Oxidation-sensitive residue review": "易氧化残基审查",
    "Deamidation review": "脱酰胺审查",
    "Asp isomerization review": "Asp 异构化审查",
    "N-terminal Q/E cyclization review": "N 端 Q/E 环化审查",
    "Cys pairing or oxidation-state review": "Cys 配对与氧化态审查",
    "Long hydrophobic stretch review": "连续疏水段审查",
    "Long charged stretch review": "连续带电段审查",
    "Manufacturability review": "可合成性审查",
    "Review signal": "审查提示",
    "Met, Trp, or Cys present.": "含 Met、Trp 或 Cys。",
    "Asn or Gln present.": "含 Asn 或 Gln。",
    "Asp residues present.": "含 Asp 残基。",
    "N-terminal Q or E motif present.": "N 端为 Q 或 E。",
    "Hydrophobic stretch length >= 6.": "疏水段长度 ≥ 6。",
    "Charged stretch length >= 6.": "带电段长度 ≥ 6。",
    "Carried from candidate risk register.": "来自候选风险登记表。",
    "This rule cannot prove actual activity, safety, stability, expression success, or formulation behavior.":
        "这条规则不能证明实际的活性、安全性、稳定性、表达成功率或制剂行为。",
    "Review signal only; not measured stability, safety, expression, or formulation behavior.":
        "仅为审查提示，不是实测的稳定性、安全性、表达或制剂行为。",
}

# Source footnotes: what was actually read, and what that does not establish.
# backend/studio/papers.py and the coverage vocabulary in backend/studio/tools.py
SOURCE_NOTES = {
    "Only the returned passages were reviewed. Numeric conditions describe the published study, "
    "not a validated recipe for this project. Figures and supplements were not read. Raw sequence "
    "strings stay hidden; molecular identity still requires exact record and chemistry verification.":
        "只审阅了返回的段落。其中的数值条件描述的是已发表研究，不是本项目可直接采用的配方。图和补充材料未读。"
        "原始序列字符串不展示；分子身份仍需核对确切记录和化学状态。",
    "The paper service could not be reached. Existing evidence is saved; no full-text verification was performed.":
        "无法连接文献服务。已有证据保留；本次未做全文核对。",
    "The open-access full text was not returned.": "未返回开放获取全文。",
    "The article response was not readable XML.": "文献返回的内容不是可解析的 XML。",
    "General review category only; no carrier compatibility is established.":
        "仅为通用综述类别；未确立载体相容性。",
}

# What part of a source was read. A small closed vocabulary, written into the footnote with
# its underscores replaced by spaces.
SOURCE_COVERAGE = {
    "full_text_excerpts": "全文摘录",
    "abstract": "摘要",
    "excerpt": "节选",
    "metadata": "仅题录",
}

# The display label on a predicted endpoint. backend/amp/tools/predictors.py writes these as
# `prediction_type`; studio.reports overrides two of them with the unit spelled out.
PREDICTION_LABELS = {
    "predicted percent hemolysis by concentration": "各浓度下的预测溶血百分比",
    "predicted HC50 uM (HemoPI2)": "预测 HC50 (µM)（HemoPI2）",
    "predicted HC50 uM": "预测 HC50 (µM)",
    "predicted MIC uM": "预测 MIC (µM)",
    "mammalian cytotoxicity risk": "哺乳细胞毒性风险",
    "hemolysis risk / HC50": "溶血风险 / HC50",
    "AMP probability (Macrel)": "AMP 概率（Macrel）",
    "AMP probability": "AMP 概率",
    "functional labels": "功能标签",
    "stability score": "稳定性评分",
    "trained baseline": "已训练基线",
    "HC50 (µM)": "HC50 (µM)",
    "IC50 (µM)": "IC50 (µM)",
}

# An external published model's own caveat about what its number is.
EXTERNAL_MODEL_NOTES = {
    "Macrel's own hemolysis call, a classification score and not an HC50. It is a second "
    "published opinion beside HemoPI2's concentration; neither converts into the other.":
        "这是 Macrel 自己的溶血判定，是一个分类得分，不是 HC50。它与 HemoPI2 给出的浓度是两个独立的"
        "已发表意见，彼此不能换算。",
    "amp_probability": "AMP 概率",
    "hemolytic_probability": "溶血概率",
    "amp_family": "AMP 家族",
    "is_amp": "判为 AMP",
    "hemolysis_note": "溶血说明",
}

# The researcher's own record, and what a record is and is not.
# backend/studio/reports.py
DECISION_RECORD = {
    "Researcher records at the time this draft was saved. Explicit choices record design intent, "
    "not experimental validation. Legacy question answers retain their original wording and are "
    "identified separately; they do not by themselves establish adoption. Long answers are "
    "excerpted; the complete originals remain in research history.":
        "以下是本稿保存时研究者已有的记录。明确的选择记录的是设计意图，不是实验验证。历史问答保留原始措辞"
        "并单独标明，其本身不构成采纳。长回答为节选；完整原文保留在研究历史中。",
    "Historical question answer — not classified as an adopted scientific choice.":
        "历史问答 —— 未归类为已采纳的科学选择。",
    "Adopted in the conversation": "在对话中采纳",
    "**Researcher's reasoning:**": "**研究者的理由：**",
    "**Revisit this choice if:**": "**出现以下情况应重新考虑：**",
}

# The formulation concern axes, which is the one vocabulary with two renderers: this file
# for the precedent sentences the server composes, and the table in
# frontend/studio/components/FormulationCard.vue for the chips in the card. It had eight of
# these sixteen, so one column of a Chinese card read 释放 / 基质结合 / 表面吸附 / 稳定性 /
# carrier compatibility / biofilm context / cytotoxicity context -- a translation table is
# only as good as its least recently updated key, and nothing was watching. A test now
# requires the three lists to hold exactly the same keys.
FORMULATION_CONCERN_ZH = {
    "aggregation": "聚集",
    "bioavailability_or_local_exposure": "生物利用度与局部暴露",
    "biofilm_context": "生物膜环境",
    "carrier_compatibility": "载体相容性",
    "cytotoxicity_context": "细胞毒性环境",
    "hemolysis_context": "溶血环境",
    "matrix_binding": "基质结合",
    "pH_context": "pH",
    "protease_context": "蛋白酶",
    "release_profile": "释放",
    "salt_context": "盐条件",
    "serum_context": "血清",
    "solubility": "溶解性",
    "stability_context": "稳定性",
    "surface_adsorption": "表面吸附",
    "toxicity_context": "毒性环境",
}


# The research cards the server names itself: the title and subtitle on the workspace,
# above the report. These are not the model's words, so an English one in a Chinese thread
# is a bug rather than a choice, and they were the first English a Chinese researcher met --
# "Candidate evaluation · pH 7.4", "16 candidates · AMP-Select, chemistry, local models,
# database neighbors". They are here, rather than inline at the three save_item calls, so
# that a test can read them without building an evaluation.
_RESEARCH_CARDS = {
    "evaluation": (
        lambda v: (f"候选评估 · pH {v['ph']:g}",
                   f"{v['count']} 条候选 · AMP-Select、化学状态、本地模型、数据库近邻"),
        lambda v: (f"Candidate evaluation · pH {v['ph']:g}",
                   f"{v['count']} candidates · AMP-Select, chemistry, local models, database neighbors")),
    "generation": (
        lambda v: (f"候选生成 · {v['batch']}", f"{v['count']} 条本地 TC-SRF 提案；未验证"),
        lambda v: (f"Candidate generation · {v['batch']}", f"{v['count']} local TC-SRF proposals; unvalidated")),
    "candidate_figure": (
        lambda v: ("候选设计空间", "来自已保存评估的计算长度与电荷"),
        lambda v: ("Candidate design space", "Calculated length and charge from saved evaluations")),
    "formulation": (
        lambda v: (f"制剂评审 · {v['subject']}",
                   f"{v['publications']} 篇文献 · {v['records']} 条已索引记录 · {v['reviews']} 条候选评审"),
        lambda v: (f"Formulation review · {v['subject']}",
                   f"{v['publications']} publications · {v['records']} indexed records · {v['reviews']} candidate reviews")),
}


def research_card(kind: str, chinese: bool, **values) -> tuple[str, str]:
    """The (title, summary) of a card the server names, in the thread's language."""
    zh, en = _RESEARCH_CARDS[kind]
    return (zh if chinese else en)(values)


def concern_label(concern: str, chinese: bool) -> str:
    if chinese:
        return FORMULATION_CONCERN_ZH.get(concern, str(concern).replace("_", " "))
    return str(concern).replace("_", " ")


PHRASEBOOK: dict[str, str] = {
    **EVIDENCE_GAPS,
    **RESIDUE_REVIEW,
    **SOURCE_NOTES,
    **PREDICTION_LABELS,
    **EXTERNAL_MODEL_NOTES,
    **DECISION_RECORD,
}

# Longest first: "Review signal" is inside "Review signal only; not measured stability, ...",
# and replacing the short one first would leave the long one half-translated.
_ORDERED = sorted(PHRASEBOOK.items(), key=lambda pair: -len(pair[0]))

# A reason that carries a count or a descriptor. The value is the part nobody translates.
_PATTERNS = (
    (re.compile(r"\b(\d+) cysteine residue\(s\) present\."), lambda m: f"含 {m[1]} 个 Cys 残基。"),
    (re.compile(r"Local synthesis difficulty descriptor is (\w+)\."),
     lambda m: f"本地合成难度描述为 {m[1]}。"),
)


def is_chinese(*texts: object) -> bool:
    """Does the researcher's own wording carry CJK? The thread's language, as the rest of
    the codebase decides it -- `bool(re.search(r"[\\u4e00-\\u9fff]", ...))`, written out by
    hand in two dozen places."""
    return any(re.search(r"[一-鿿]", str(text or "")) for text in texts)


def localise(text: str) -> str:
    """Rewrite the English the server composed. Anything not in the table is left alone."""
    for english, chinese in _ORDERED:
        if english in text:
            text = text.replace(english, chinese)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def phrase(english: str, chinese: bool) -> str:
    """One string, in the thread's language. Unknown English is returned unchanged."""
    return PHRASEBOOK.get(english, english) if chinese else english


# A dose point in a predicted series, named after the concentration it was read at. There is
# one of these per reference concentration and the set changes with the model, so it is a
# pattern rather than a row in the table.
_AT_CONCENTRATION = re.compile(r"^at_(\d+(?:\.\d+)?)_uM$")


def field_label(key: str, chinese: bool) -> str:
    """The name of a field as it is shown beside its value."""
    if not chinese:
        return key
    if key in PHRASEBOOK:
        return PHRASEBOOK[key]
    at = _AT_CONCENTRATION.match(key)
    if at:
        return f"{at[1]} µM 时"
    return key


def coverage_phrase(coverage: str, chinese: bool) -> str:
    if chinese:
        return SOURCE_COVERAGE.get(coverage, coverage.replace("_", " "))
    return str(coverage).replace("_", " ")


_CODE_OR_TARGET = re.compile(r"```.*?```|`[^`\n]*`|\]\([^)\s]*\)|https?://\S+|<[^>\n]*>", re.S)


def space_cjk_and_latin(text):
    """Put the space back between a Chinese character and a Latin word.

    Every other sentence in these documents has it -- 用 A280, 按 16 条 -- and then
    one reads 如果carrier, 主要readout, 每个工位SOP. It is the same rule the splice
    already restores after a correction; this is the model's own prose, where it is
    simply missed sometimes. Code spans, link targets and URLs are left alone,
    because a space inside one of those breaks it.
    """
    def spaced(chunk):
        chunk = re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])", " ", chunk)
        return re.sub(r"(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])", " ", chunk)

    out, last = [], 0
    for match in _CODE_OR_TARGET.finditer(str(text or "")):
        out.append(spaced(text[last:match.start()]))
        out.append(match.group(0))
        last = match.end()
    out.append(spaced(str(text or "")[last:]))
    return "".join(out)


def has_non_english_script(text):
    """Catch stray prose scripts while preserving scientific notation and names.

    English scientific cards may use Greek symbols, accented Latin names and
    mathematical letters. Other alphabetic scripts require a language rewrite,
    rather than deleting characters and silently changing a choice.
    """
    import unicodedata
    for char in str(text or ""):
        if not char.isalpha():
            continue
        name = unicodedata.name(char, "")
        if not any(script in name for script in ("LATIN", "GREEK", "MATHEMATICAL")) and name != "MICRO SIGN":
            return True
    return False


def chat_is_chinese(messages):
    """Mirrors the frontend's conversationLanguage(): looks across the last
    several user turns, not just the latest one, so a short technical decision
    reply (a vector name, a candidate id) with no CJK characters does not flip
    the trace log's language away from an otherwise all-Chinese conversation.
    Accepts either OpenAI-style ({"content": ...}) or store-snapshot-style
    ({"text": ...}) message dicts."""
    # Clicking a saved option repeats the program's wording, not the researcher's
    # language preference. In particular, older English threads contain Chinese
    # option labels. Free-text replies remain language cues.
    recent=[str(m.get("language_text", m.get("content") or m.get("text") or "")) for m in reversed(messages)
            if m.get("role")=="user" and not m.get("is_option_response")][:6]
    return bool(re.search(r"[㐀-鿿]","".join(recent)))
