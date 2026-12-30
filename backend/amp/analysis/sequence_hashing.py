from __future__ import annotations

import hashlib

from amp.tools.sequence_utils import normalize_sequence


def stable_sequence_hash(sequence: str, *, prefix: str = "sha256") -> str:
    normalized = normalize_sequence(sequence)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"
