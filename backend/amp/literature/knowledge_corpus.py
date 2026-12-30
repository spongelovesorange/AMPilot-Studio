from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from runtime.project_paths import runtime_root


REQUIRED_EVIDENCE_FIELDS = ("source_name", "source_url", "license", "retrieved_at", "provenance")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+\-/.]{1,}|[\u4e00-\u9fff]+", re.IGNORECASE)
_CHUNK_CACHE: dict[str, tuple[int, int, list[dict[str, Any]]]] = {}
_PROMPT_SEED_CACHE: dict[str, tuple[int, int, str]] = {}


def amp_corpus_root() -> Path:
    return runtime_root() / "knowledge" / "amp_corpus"


def amp_corpus_manifest_path() -> Path:
    return amp_corpus_root() / "manifest.json"


def amp_corpus_chunks_path() -> Path:
    return amp_corpus_root() / "chunks.jsonl"


def amp_corpus_system_prompt_seed_path() -> Path:
    return amp_corpus_root() / "system_prompt_seed.md"


def load_amp_corpus_manifest() -> dict[str, Any]:
    path = amp_corpus_manifest_path()
    if not path.exists():
        return {
            "schema": "ampilot_amp_knowledge_corpus_v1",
            "status": "missing",
            "document_count": 0,
            "chunk_count": 0,
            "rag_eligible_chunk_count": 0,
            "safe_for_system_prompt_chunk_count": 0,
            "path": str(path),
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "schema": "ampilot_amp_knowledge_corpus_v1",
            "status": "invalid",
            "error": str(exc)[:240],
            "document_count": 0,
            "chunk_count": 0,
            "rag_eligible_chunk_count": 0,
            "safe_for_system_prompt_chunk_count": 0,
            "path": str(path),
        }
    if isinstance(payload, dict):
        payload.setdefault("status", "ready")
        payload.setdefault("path", str(path))
        return payload
    return {
        "schema": "ampilot_amp_knowledge_corpus_v1",
        "status": "invalid",
        "document_count": 0,
        "chunk_count": 0,
        "rag_eligible_chunk_count": 0,
        "safe_for_system_prompt_chunk_count": 0,
        "path": str(path),
    }


def load_amp_corpus_system_prompt_seed(max_chars: int = 1800) -> str:
    path = amp_corpus_system_prompt_seed_path()
    if not path.exists():
        return ""
    stat = path.stat()
    key = str(path)
    cached = _PROMPT_SEED_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2][:max_chars]
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return ""
    text = " ".join(text.split())
    _PROMPT_SEED_CACHE[key] = (stat.st_mtime_ns, stat.st_size, text)
    return text[:max_chars]


def _jsonl_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    stat = path.stat()
    key = str(path)
    cached = _CHUNK_CACHE.get(key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]

    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    _CHUNK_CACHE[key] = (stat.st_mtime_ns, stat.st_size, rows)
    return rows


def _tokens(text: str) -> list[str]:
    base = [match.group(0).lower() for match in _TOKEN_RE.finditer(str(text or ""))]
    expanded: list[str] = []
    for token in base:
        expanded.append(token)
        if token in {"amp", "amps"}:
            expanded.extend(["antimicrobial", "peptide", "peptides"])
        elif token in {"ll37", "ll-37"}:
            expanded.extend(["ll37", "ll-37", "cathelicidin", "hcap18"])
        elif token in {"formulation", "formulations"}:
            expanded.extend(["hydrogel", "liposome", "nanoparticle", "delivery"])
        elif token == "hydrogel":
            expanded.extend(["wound", "dressing", "release"])
    return list(dict.fromkeys(token for token in expanded if len(token) >= 2))


def _safe_text(value: Any, limit: int = 900) -> str:
    text = " ".join(str(value or "").replace("\n", " ").split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _has_required_evidence_fields(row: dict[str, Any]) -> bool:
    return all(str(row.get(field) or "").strip() for field in REQUIRED_EVIDENCE_FIELDS)


def _blocked_by_safety_flags(row: dict[str, Any]) -> bool:
    flags = row.get("safety_flags") if isinstance(row.get("safety_flags"), dict) else {}
    return bool(flags.get("sop_like") or flags.get("sequence_edit_strategy"))


def _chunk_search_text(row: dict[str, Any]) -> tuple[str, str, str, str]:
    title = str(row.get("title") or "")
    source = " ".join(str(row.get(key) or "") for key in ("source_name", "source_type"))
    tags = " ".join(str(item) for item in (row.get("tags") or []) if isinstance(item, (str, int, float)))
    body = str(row.get("text") or "")
    return title.lower(), tags.lower(), source.lower(), body.lower()


def _score_chunk(row: dict[str, Any], query: str, terms: list[str]) -> float:
    title, tags, source, body = _chunk_search_text(row)
    query_low = str(query or "").strip().lower()
    score = 0.0
    if query_low and len(query_low) > 4:
        if query_low in title:
            score += 10.0
        if query_low in body:
            score += 5.0
    for term in terms:
        if term in title:
            score += 7.0
        if term in tags:
            score += 4.0
        if term in source:
            score += 2.0
        body_count = body.count(term)
        if body_count:
            score += min(5.0, 1.25 * body_count)
    priority = row.get("priority")
    try:
        score += min(max(float(priority), 0.0), 1.0) * 2.0
    except Exception:
        pass
    text_len = len(str(row.get("text") or ""))
    if text_len:
        score += min(math.log10(text_len + 1), 3.0) * 0.15
    return round(score, 6)


def search_amp_corpus(
    query: str,
    *,
    limit: int = 8,
    include_non_rag_eligible: bool = False,
) -> dict[str, Any]:
    """Search the local AMP corpus and return provenance-preserving chunks.

    This is deliberately lexical and local-only for now. It is meant to feed an
    LLM answer with auditable context, not to make biological design decisions.
    """
    path = amp_corpus_chunks_path()
    manifest = load_amp_corpus_manifest()
    terms = _tokens(query)
    if not terms:
        return {
            "status": "empty_query",
            "query": query,
            "hits": [],
            "manifest": manifest,
            "retrieval_policy": "local_metadata_only",
        }

    rows = _jsonl_rows(path)
    scored: list[dict[str, Any]] = []
    skipped = {
        "not_rag_eligible": 0,
        "missing_provenance": 0,
        "safety_flagged": 0,
        "not_relevant": 0,
    }
    for row in rows:
        if not include_non_rag_eligible and not bool(row.get("rag_eligible")):
            skipped["not_rag_eligible"] += 1
            continue
        if not _has_required_evidence_fields(row):
            skipped["missing_provenance"] += 1
            continue
        if _blocked_by_safety_flags(row):
            skipped["safety_flagged"] += 1
            continue
        score = _score_chunk(row, query, terms)
        if score <= 0:
            skipped["not_relevant"] += 1
            continue
        scored.append({**row, "score": score})

    scored.sort(key=lambda item: (float(item.get("score") or 0), float(item.get("priority") or 0)), reverse=True)
    hits: list[dict[str, Any]] = []
    for rank, row in enumerate(scored[: max(0, limit)], start=1):
        hits.append(
            {
                "rank": rank,
                "score": row.get("score"),
                "chunk_id": row.get("chunk_id"),
                "source_id": row.get("source_id"),
                "source_type": row.get("source_type"),
                "source_name": row.get("source_name"),
                "source_url": row.get("source_url"),
                "license": row.get("license"),
                "retrieved_at": row.get("retrieved_at"),
                "provenance": row.get("provenance"),
                "title": _safe_text(row.get("title"), 220),
                "text": _safe_text(row.get("text"), 900),
                "tags": row.get("tags") if isinstance(row.get("tags"), list) else [],
                "priority": row.get("priority"),
                "safe_for_system_prompt": bool(row.get("safe_for_system_prompt")),
                "safety_flags": row.get("safety_flags") if isinstance(row.get("safety_flags"), dict) else {},
                "text_sha256": row.get("text_sha256"),
                "retrieval_policy": "local_metadata_only",
            }
        )

    return {
        "status": "ready" if path.exists() else "missing",
        "query": query,
        "hits": hits,
        "hit_count": len(hits),
        "searched_chunk_count": len(rows),
        "skipped": skipped,
        "manifest": manifest,
        "retrieval_policy": "local_metadata_only",
    }
