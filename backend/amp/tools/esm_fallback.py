"""Optional ESM2 development fallback route.

The default route is deterministic and offline so the app remains usable in
locked-down demo environments. Production candidate proposal should use the
configured TC-SRF / flow-matching generator.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from runtime.project_paths import repo_root, esm2_model_root

ALLOWED_AA = set("ACDEFGHIKLMNPQRSTVWY")


def _repo_root() -> Path:
    return repo_root()


def _esm2_model_path() -> Path:
    return esm2_model_root()


def esm2_available() -> bool:
    enabled = os.getenv("AEGIS_ESM2_ENABLED")
    if enabled is not None and enabled.strip() != "1":
        return False
    model_path = _esm2_model_path()
    if not (model_path / "config.json").exists():
        return False
    try:
        import transformers  # noqa: F401
        import torch  # noqa: F401

        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def _load_esm2():
    from transformers import AutoModelForMaskedLM, AutoTokenizer, logging as hf_logging

    hf_logging.set_verbosity_error()
    model_path = str(_esm2_model_path())
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    model = AutoModelForMaskedLM.from_pretrained(model_path, local_files_only=True)
    model.eval()
    return tokenizer, model


def _resize_seed(template: str, target_len: int, motif: str) -> str:
    seed = "".join(ch for ch in str(template or "").upper() if ch in ALLOWED_AA)
    if not seed:
        seed = motif * max(1, target_len)
    if len(seed) < target_len:
        seed = (seed + motif * target_len)[:target_len]
    return seed[:target_len]


def _offline_candidates(seed_templates: list[str], length_range: list[int], count: int, model_status: str) -> list[dict[str, Any]]:
    lo = int(length_range[0] or 12)
    hi = int(length_range[1] or max(lo, 25))
    width = max(hi - lo + 1, 1)
    rows = []
    motifs = ["KK", "RW", "GH", "KL", "FR", "LA"]
    for idx in range(max(0, int(count or 0))):
        template = seed_templates[idx % len(seed_templates)]
        target_len = lo + (idx % width)
        core = _resize_seed(template, target_len, motifs[idx % len(motifs)])
        if idx % 2 == 0 and len(core) >= 4:
            core = core[:-2] + motifs[idx % len(motifs)]
        rows.append(
            {
                "sequence": core,
                "source": "esm2",
                "generation_rationale": "ESM2 fallback route; deterministic offline proxy",
                "modifications": ["none"],
                "constraint_tags": ["esm2_fallback", model_status],
                "model_status": model_status,
                "status": "generated",
                "risk_flags": ["model_proxy"],
            }
        )
    return rows


def _select_amino_acid(tokenizer, logits, rank_offset: int) -> str | None:
    import torch

    ranked = torch.topk(logits, k=min(32, logits.shape[-1])).indices.tolist()
    usable: list[str] = []
    for token_id in ranked:
        token = str(tokenizer.convert_ids_to_tokens(int(token_id))).replace(" ", "")
        if token in ALLOWED_AA and token not in usable:
            usable.append(token)
    if not usable:
        return None
    return usable[rank_offset % len(usable)]


def _generate_with_local_esm2(seed_templates: list[str], length_range: list[int], count: int) -> list[dict[str, Any]]:
    import torch

    tokenizer, model = _load_esm2()
    mask_token = tokenizer.mask_token or "<mask>"
    lo = int(length_range[0] or 12)
    hi = int(length_range[1] or max(lo, 25))
    width = max(hi - lo + 1, 1)
    rows: list[dict[str, Any]] = []
    motifs = ["KK", "RW", "GH", "KL", "FR", "LA"]
    for idx in range(max(0, int(count or 0))):
        target_len = lo + (idx % width)
        seed = list(_resize_seed(seed_templates[idx % len(seed_templates)], target_len, motifs[idx % len(motifs)]))
        if len(seed) < 4:
            continue
        mask_positions = sorted({idx % len(seed), (idx * 3 + 2) % len(seed)})
        masked = list(seed)
        for pos in mask_positions:
            masked[pos] = mask_token
        masked_sequence = "".join(masked)
        inputs = tokenizer(masked_sequence, return_tensors="pt")
        mask_ids = (inputs["input_ids"][0] == tokenizer.mask_token_id).nonzero(as_tuple=True)[0].tolist()
        with torch.no_grad():
            logits = model(**inputs).logits[0]
        for local_rank, token_idx in enumerate(mask_ids):
            aa = _select_amino_acid(tokenizer, logits[token_idx], idx + local_rank)
            if aa:
                seed[mask_positions[local_rank]] = aa
        rows.append(
            {
                "sequence": "".join(seed),
                "source": "esm2",
                "generation_rationale": "ESM2 local masked-LM proposal route",
                "modifications": ["none"],
                "constraint_tags": ["esm2_fallback", "local_model"],
                "model_status": "local_esm2_enabled",
                "status": "generated",
                "risk_flags": [],
            }
        )
    return rows


def generate_esm2_fallback(seed_templates: list[str], length_range: list[int], count: int = 10) -> list[dict[str, Any]]:
    """Return an ESM2-route candidate pool."""

    if not seed_templates:
        seed_templates = ["KLAKLLKLAKLL"]
    if not esm2_available():
        return _offline_candidates(seed_templates, length_range, count, "proxy_offline")
    try:
        rows = _generate_with_local_esm2(seed_templates, length_range, count)
        if rows:
            return rows
    except Exception:
        return _offline_candidates(seed_templates, length_range, count, "proxy_error")
    return _offline_candidates(seed_templates, length_range, count, "proxy_empty")
