"""Reject choices that promise an unavailable catalog-to-sequence operation."""
import re


def validate_catalog_choices(question, why, options):
    for option in options:
        if not isinstance(option, dict):
            continue
        label = str(option.get("label") or "")
        description = str(option.get("description") or "")
        text = label + " " + description
        catalog = re.search(r"\bcatalog(?:ue)?\b|目录记录|数据库记录", text, re.I)
        action = re.search(r"\b(?:build|construct|import|convert)\b|构建|插入|导入", text, re.I)
        reference_only = re.search(r"reference[- ]only|evidence[- ]only|planning[- ]only|仅.*(?:参考|规划)|不.*构建", text, re.I)
        if catalog and action and not reference_only:
            raise ValueError(
                "This option promises a catalog-to-sequence operation that is not available. "
                "Catalog records are evidence, not candidate sequence attachments, and may merge molecular forms. "
                "Do not offer to build/import an insert directly from a catalog record. Offer an exact "
                "researcher-supplied FASTA/sequence, an existing candidate attachment, or explicitly "
                "reference-only planning. Explain the input requirement before the choice is shown. "
                "Rewrite this same question with feasible alternatives; do not claim a construct was made.")
