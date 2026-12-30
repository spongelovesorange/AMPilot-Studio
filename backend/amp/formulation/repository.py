from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from runtime.project_paths import runtime_root

from .schemas import FormulationEvidenceCard


def formulation_data_root() -> Path:
    root = runtime_root() / "formulation"
    root.mkdir(parents=True, exist_ok=True)
    return root


def default_evidence_path() -> Path:
    return formulation_data_root() / "formulation_evidence.json"


def _plain(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "json"):
        return json.loads(value.model_dump_json())
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def save_evidence_cards(cards: Iterable[FormulationEvidenceCard], path: str | Path | None = None) -> Path:
    target = Path(path) if path else default_evidence_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = [_plain(card) for card in cards]
    target.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_evidence_cards(path: str | Path | None = None) -> list[FormulationEvidenceCard]:
    source = Path(path) if path else default_evidence_path()
    if not source.exists():
        return []
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = payload.get("evidence", []) if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return []
    cards: list[FormulationEvidenceCard] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            cards.append(FormulationEvidenceCard(**row))
        except Exception:
            continue
    return cards


def evidence_status(path: str | Path | None = None) -> dict[str, Any]:
    source = Path(path) if path else default_evidence_path()
    cards = load_evidence_cards(source)
    return {
        "path": str(source),
        "exists": source.exists(),
        "record_count": len(cards),
        "source_types": sorted({str(card.source_type) for card in cards}),
        "formulation_types": sorted({str(card.formulation_type) for card in cards}),
    }
