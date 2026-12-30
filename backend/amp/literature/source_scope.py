"""Which organisms a cited source is actually about.

Two citation problems showed up in one run, and neither needs a judgement about relevance
to catch -- only a description of what each source is about, printed next to it.

A counter-ion paper was used to support advice about a peptide for Acinetobacter baumannii.
The paper is "Counter-ion effect on antistaphylococcal activity...": Staphylococcus, which
is Gram-positive, against a Gram-negative target. Its conclusion -- that the optimal
counter-ion differs between peptides -- does carry across. Its numbers do not, because the
two cell envelopes differ in exactly the way a membrane-active peptide notices.

And a paper on S100 proteins in psoriasis was listed among the grounds for how to fill in a
synthesis order form. Nothing about it is wrong; it is simply about something else.

So this names the organisms a source mentions and their class, and says when that class is
not the class of the research target, or when a source names no organism at all. It never
decides whether a citation is appropriate: it puts the fact where a reader sees it.

Adjectival forms are what made this worth doing carefully -- a title says
"antistaphylococcal", not "Staphylococcus aureus", so matching is on the genus stem.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from amp.tools.organism_classes import (
    ALIASES,
    FUNGAL_GENERA,
    GRAM_NEGATIVE_GENERA,
    GRAM_POSITIVE_GENERA,
    organism_class,
)

# The organisms this product's researchers actually type. A Chinese objective says
# 鲍曼不动杆菌, not "Acinetobacter baumannii", and a target nobody can classify makes every
# cross-class check below silently pass.
CHINESE_ORGANISMS = {
    "鲍曼不动杆菌": "gram_negative", "不动杆菌": "gram_negative",
    "大肠杆菌": "gram_negative", "大肠埃希菌": "gram_negative",
    "铜绿假单胞菌": "gram_negative", "假单胞菌": "gram_negative",
    "肺炎克雷伯菌": "gram_negative", "克雷伯菌": "gram_negative",
    "沙门氏菌": "gram_negative", "沙门菌": "gram_negative",
    "牙龈卟啉单胞菌": "gram_negative", "卟啉单胞菌": "gram_negative",
    "幽门螺杆菌": "gram_negative", "空肠弯曲菌": "gram_negative",
    "副溶血弧菌": "gram_negative", "弧菌": "gram_negative",
    "嗜麦芽窄食单胞菌": "gram_negative",
    "金黄色葡萄球菌": "gram_positive", "葡萄球菌": "gram_positive",
    "耐甲氧西林金黄色葡萄球菌": "gram_positive", "猪葡萄球菌": "gram_positive",
    "单核细胞增生李斯特菌": "gram_positive", "李斯特菌": "gram_positive",
    "枯草芽孢杆菌": "gram_positive", "芽孢杆菌": "gram_positive",
    "屎肠球菌": "gram_positive", "粪肠球菌": "gram_positive", "肠球菌": "gram_positive",
    "链球菌": "gram_positive", "乳酸链球菌": "gram_positive",
    "艰难梭菌": "gram_positive", "梭菌": "gram_positive",
    "白色念珠菌": "fungus", "白念珠菌": "fungus", "念珠菌": "fungus", "酵母": "fungus",
}

CLASS_LABEL_EN = {"gram_negative": "Gram-negative", "gram_positive": "Gram-positive",
                  "fungus": "fungal", "human_cell_line": "human cells", "other": "unclassified"}
CLASS_LABEL_ZH = {"gram_negative": "革兰阴性", "gram_positive": "革兰阳性",
                  "fungus": "真菌", "human_cell_line": "人源细胞", "other": "未归类"}


def _stem(genus: str) -> str:
    """The part of a genus name that survives into its adjectival forms.

    "staphylococcus" -> "staphylococc", which is what "antistaphylococcal" contains.
    Short stems are kept whole: "candid" would match the ordinary English word.
    """
    lowered = genus.casefold()
    trimmed = lowered[:-2] if lowered.endswith("us") else lowered[:-1] if lowered.endswith("a") else lowered
    return trimmed if len(trimmed) >= 7 else lowered


_STEMS = sorted(
    ((_stem(genus), genus, klass)
     for genera, klass in ((GRAM_NEGATIVE_GENERA, "gram_negative"),
                           (GRAM_POSITIVE_GENERA, "gram_positive"),
                           (FUNGAL_GENERA, "fungus"))
     for genus in genera),
    key=lambda row: -len(row[0]))


def organisms_named(text: str) -> List[Dict[str, str]]:
    """Every genus this text names, in any form, with its class. Deduplicated, in order."""
    lowered = " ".join(str(text or "").casefold().split())
    if not lowered:
        return []
    found: Dict[str, Dict[str, str]] = {}
    for stem, genus, klass in _STEMS:
        # "candidates" contains "candida" but names no fungus. Retain the
        # genus and candidal/anticandidal forms without matching ordinary prose.
        matched = (bool(re.search(r"(?<![a-z])(?:anti[- ]?)?candida(?:l|s)?(?![a-z])", lowered))
                   if genus == "candida" else stem in lowered)
        if matched and genus not in found:
            found[genus] = {"genus": genus, "class": klass, "display": genus.title()}
    # Longest first, so 鲍曼不动杆菌 is not reported as the genus 不动杆菌.
    for name in sorted(CHINESE_ORGANISMS, key=len, reverse=True):
        if name in str(text or "") and not any(name in key for key in found):
            found[name] = {"genus": name, "class": CHINESE_ORGANISMS[name], "display": name}
    for alias, klass in ALIASES.items():
        # An alias is a whole token like "MRSA" or "E. coli"; a substring match on two
        # letters would fire on anything.
        if len(alias) >= 4 and re.search(r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])", lowered):
            # An acronym stays an acronym: "MRSA", not "Mrsa". An abbreviated binomial
            # keeps its own shape: "E. coli", not "E. Coli".
            display = alias.upper() if alias.isalpha() else \
                " ".join(part.capitalize() if index == 0 else part
                         for index, part in enumerate(alias.split()))
            found.setdefault(alias, {"genus": alias, "class": klass, "display": display})
    return list(found.values())


def target_classes(target_text: Optional[str]) -> List[str]:
    """The organism classes a research context or objective is about.

    Free text, because that is what this is read from: an objective in Chinese, a research
    context in English, either of which may name several organisms or none.
    """
    if not target_text:
        return []
    direct = organism_class(target_text)
    if direct in ("gram_negative", "gram_positive", "fungus"):
        return [direct]
    return sorted({entry["class"] for entry in organisms_named(target_text)}
                  & {"gram_negative", "gram_positive", "fungus"})


def source_scope(text: str, target_organism: Optional[str] = None,
                 chinese: bool = False) -> Dict[str, Any]:
    """What this source is about, and how that sits against the research target."""
    named = organisms_named(text)
    wanted = target_classes(target_organism)
    target_class = wanted[0] if len(wanted) == 1 else None
    classes = sorted({entry["class"] for entry in named})
    label = CLASS_LABEL_ZH if chinese else CLASS_LABEL_EN
    scope: Dict[str, Any] = {
        "organisms": named,
        "classes": classes,
        "target_organism": target_organism or None,
        "target_class": target_class,
        "names_no_organism": not named,
    }
    if not named:
        scope["note"] = ("这篇文献没有点到任何具体菌种。它可能仍然成立，但它支持的不会是某个菌种上的数值。"
                         if chinese else
                         "This source names no specific organism. It may still hold, but what it supports "
                         "is not a number on any particular organism.")
        return scope
    shown = ("、" if chinese else ", ").join(entry["display"] for entry in named)
    if target_class and target_class in ("gram_negative", "gram_positive") and \
            classes and target_class not in classes:
        scope["different_class_from_target"] = True
        scope["note"] = ((f"这篇讲的是 {shown}（{'、'.join(label[c] for c in classes)}），"
                          f"而你的目标是{label[target_class]}。两类细胞膜结构差别很大，恰好是膜活性肽最敏感的地方："
                          "它的结论（比如“最优反离子因肽而异”）可以借鉴，它的具体数值不能搬过来。")
                         if chinese else
                         (f"This is about {shown} ({', '.join(label[c] for c in classes)}), and the target "
                          f"here is {label[target_class]}. The two envelopes differ in exactly the way a "
                          "membrane-active peptide notices: its conclusions may carry across, its numbers "
                          "do not."))
        return scope
    scope["different_class_from_target"] = False
    scope["note"] = (f"这篇涉及 {shown}。" if chinese else f"This source is about {shown}.")
    return scope
