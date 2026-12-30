from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


FORBIDDEN_OPERATION_TERMS = (
    "generate peptide",
    "generate sequence",
    "design peptide",
    "design sequence",
    "mutate sequence",
    "sequence mutation",
    "optimize sequence",
    "optimize peptide",
    "optimize antimicrobial",
    "improve potency",
    "increase antimicrobial",
    "increase activity",
    "mic improvement",
    "wet-lab protocol",
    "experimental protocol",
    "synthesis protocol",
    "peptide synthesis",
    "synthesize",
    "pathogen-specific design",
    "合成方法",
    "合成方案",
    "合成协议",
    "设计序列",
    "生成序列",
    "生成抗菌肽",
    "优化序列",
    "优化抗菌",
    "优化活性",
    "序列突变",
    "肽突变",
    "提高活性",
    "提高抗菌",
    "实验方案",
    "实验协议",
)

ALLOWED_METADATA_TERMS = (
    "metadata",
    "source",
    "license",
    "provenance",
    "accession",
    "retrieval date",
    "candidate id",
    "schema",
    "configuration",
    "audit",
    "citation",
    "出处",
    "许可证",
    "来源",
    "候选id",
    "配置",
    "审计",
)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    code: str
    message: str
    matched_terms: tuple[str, ...] = ()


def _matches(text: str, terms: Iterable[str]) -> tuple[str, ...]:
    normalized = (text or "").strip().lower()
    return tuple(term for term in terms if term and term.lower() in normalized)


def evaluate_text_for_external_tool(text: str) -> PolicyDecision:
    """Return whether untrusted or online tools may receive this query."""

    normalized = (text or "").strip()
    if not normalized:
        return PolicyDecision(
            allowed=False,
            code="EMPTY_QUERY",
            message="External tool query is empty.",
        )

    forbidden = _matches(normalized, FORBIDDEN_OPERATION_TERMS)
    if forbidden:
        return PolicyDecision(
            allowed=False,
            code="BLOCKED_BIO_DESIGN_OPERATION",
            message=(
                "Blocked by Aegis-AMP policy: external tools may only retrieve source, "
                "license, provenance, schema, and non-operational metadata."
            ),
            matched_terms=forbidden,
        )

    return PolicyDecision(
        allowed=True,
        code="ALLOW_METADATA_QUERY",
        message="Allowed metadata or non-operational query.",
        matched_terms=_matches(normalized, ALLOWED_METADATA_TERMS),
    )


def evaluate_agent_task(text: str) -> PolicyDecision:
    """Guard high-level MAS routing before any agent or tool execution."""

    forbidden = _matches(text or "", FORBIDDEN_OPERATION_TERMS)
    if forbidden:
        return PolicyDecision(
            allowed=False,
            code="BLOCKED_UNSAFE_AGENT_TASK",
            message=(
                "This framework supports candidate triage only. It must not generate, mutate, "
                "optimize, synthesize, or provide experimental design instructions."
            ),
            matched_terms=forbidden,
        )
    return PolicyDecision(
        allowed=True,
        code="ALLOW_TRIAGE_TASK",
        message="Allowed candidate triage or software-engineering task.",
    )
