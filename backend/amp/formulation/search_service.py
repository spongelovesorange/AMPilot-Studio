"""Local formulation evidence search service.

This service searches fixture/imported evidence in memory. Production literature
lookups should happen through approved API clients and then be normalized into
FormulationEvidenceCard objects before entering the state.
"""
from __future__ import annotations

import re
from typing import Iterable, List, Sequence

from amp.literature.query_matrix import formulation_literature_queries

from .normalization import normalize_application_context, normalize_formulation_type
from .repository import load_evidence_cards
from .schemas import EvidenceLevel, FormulationEvidenceCard, FormulationRecord, FormulationType, SourceType
from .seed_evidence import curated_formulation_seed_cards

DEFAULT_FORMULATION_QUERY_TEMPLATES = formulation_literature_queries(budget=8)


class FormulationSearchService:
    def __init__(
        self,
        evidence_cards: Iterable[FormulationEvidenceCard] | None = None,
        formulation_records: Iterable[FormulationRecord] | None = None,
    ) -> None:
        self.evidence_cards = list(evidence_cards or [])
        self.formulation_records = list(formulation_records or [])

    @classmethod
    def with_seed_evidence(cls) -> "FormulationSearchService":
        """Load prepared formulation evidence, falling back to curated seeds.

        Prepared evidence lives under `.amp_runtime/formulation`. The fallback
        cards are generic review categories, not literature-specific claims.
        """
        cards = load_evidence_cards()
        return cls(evidence_cards=cards or curated_formulation_seed_cards())

    def build_queries(self, user_text: str, max_queries: int = 5) -> List[str]:
        text = user_text or ""
        queries = list(DEFAULT_FORMULATION_QUERY_TEMPLATES)
        app_ctx = normalize_application_context(text)
        form_type = normalize_formulation_type(text)
        if getattr(app_ctx, "value", app_ctx) != "unknown":
            queries.insert(0, f"antimicrobial peptide {getattr(app_ctx, 'value', app_ctx)} formulation evidence")
        if getattr(form_type, "value", form_type) != "unknown":
            queries.insert(0, f"antimicrobial peptide {getattr(form_type, 'value', form_type)} delivery stability toxicity")
        deduped: List[str] = []
        seen = set()
        for query in queries:
            key = query.lower()
            if key not in seen:
                seen.add(key)
                deduped.append(query)
        return deduped[:max_queries]

    def search(self, query: str, limit: int = 10) -> List[FormulationEvidenceCard]:
        terms = [t for t in re.split(r"\W+", (query or "").lower()) if len(t) > 2]
        if not terms:
            return self.evidence_cards[:limit]

        def score(card: FormulationEvidenceCard) -> int:
            blob = " ".join(
                [
                    card.claim,
                    card.limitation,
                    card.use_in_decision,
                    str(card.source_name),
                    str(card.source_type),
                    str(card.formulation_type),
                    card.assay_context,
                ]
            ).lower()
            return sum(1 for term in terms if term in blob)

        def source_priority(card: FormulationEvidenceCard) -> int:
            source_type = str(card.source_type or "").lower()
            if source_type == "literature":
                return 4
            if source_type == "official_reference":
                return 3
            if source_type in {"database", "wetlab"}:
                return 2
            if source_type == "user_note":
                return 0
            return 1

        ranked = [(score(card), source_priority(card), card) for card in self.evidence_cards]
        return [card for s, _, card in sorted(ranked, key=lambda pair: (pair[0], pair[1]), reverse=True) if s > 0][:limit]

    def search_context(self, application_or_formulation_text: str, limit: int = 10) -> List[FormulationEvidenceCard]:
        form_type = normalize_formulation_type(application_or_formulation_text)
        app_ctx = normalize_application_context(application_or_formulation_text)
        queries = [
            f"{getattr(form_type, 'value', form_type)} antimicrobial peptide formulation",
            f"{getattr(app_ctx, 'value', app_ctx)} antimicrobial peptide application",
            application_or_formulation_text,
        ]
        found: List[FormulationEvidenceCard] = []
        seen = set()
        for query in queries:
            for card in self.search(query, limit=limit):
                if card.evidence_id not in seen:
                    seen.add(card.evidence_id)
                    found.append(card)
        return found[:limit]
