"""One organism-name classifier for the service layer, so the API and the table agree."""
from __future__ import annotations

from ..tools.organism_classes import organism_class


def organism_class_of(name: str) -> str:
    return organism_class(str(name or ""))
