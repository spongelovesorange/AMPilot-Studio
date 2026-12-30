"""A cached HC50 belongs to the model that produced it.

The cache key was the sequence alone. Retrain or replace the weights and every sequence
already seen keeps returning the old number -- silently, for a value the researcher reads as
this model's prediction. The repository pins every fetched asset by SHA-256 precisely so that
a result can be traced to the files behind it; this asks the same question at the point of
use.
"""
import hashlib
from pathlib import Path

import pytest

from amp.tools import hemopi2_adapter as adapter


def test_the_cache_path_carries_the_model_identity(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, "workspace_root", lambda: tmp_path)
    adapter._model_identity.cache_clear()
    monkeypatch.setattr(adapter, "_model_identity", lambda: "aaaaaaaaaaaa")
    first = adapter._cache_path("KRWWKWWRRWKK")
    monkeypatch.setattr(adapter, "_model_identity", lambda: "bbbbbbbbbbbb")
    second = adapter._cache_path("KRWWKWWRRWKK")
    assert first != second, "the same sequence under two models must not share a cache entry"
    assert first.name == second.name, "the sequence part of the key is unchanged"
    assert "aaaaaaaaaaaa" in str(first) and "bbbbbbbbbbbb" in str(second)


def test_the_identity_changes_when_the_weights_change(monkeypatch, tmp_path):
    model = tmp_path / "hemopi2" / "Model"
    model.mkdir(parents=True)
    (model / "HemoPI2_reg.sav").write_bytes(b"regressor-v1")
    (model / "pytorch_model.bin").write_bytes(b"weights-v1")
    monkeypatch.setattr(adapter, "hemopi2_configured", lambda: {"root": str(tmp_path)})

    adapter._model_identity.cache_clear()
    before = adapter._model_identity()
    (model / "pytorch_model.bin").write_bytes(b"weights-v2")
    adapter._model_identity.cache_clear()
    after = adapter._model_identity()
    assert before != after, "replacing the weights must change the identity"


def test_a_missing_model_is_named_rather_than_pretended(monkeypatch, tmp_path):
    monkeypatch.setattr(adapter, "hemopi2_configured", lambda: {"root": str(tmp_path)})
    adapter._model_identity.cache_clear()
    assert adapter._model_identity() == "absent"


def test_the_identity_is_read_once_per_process(monkeypatch, tmp_path):
    """130 MB of weights cannot be hashed per call."""
    model = tmp_path / "hemopi2" / "Model"
    model.mkdir(parents=True)
    (model / "HemoPI2_reg.sav").write_bytes(b"x" * 1024)
    (model / "pytorch_model.bin").write_bytes(b"y" * 1024)
    reads = {"n": 0}
    real_open = Path.open

    def counting_open(self, *args, **kwargs):
        if self.name.endswith((".sav", ".bin")):
            reads["n"] += 1
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(adapter, "hemopi2_configured", lambda: {"root": str(tmp_path)})
    monkeypatch.setattr(Path, "open", counting_open)
    adapter._model_identity.cache_clear()
    for _ in range(5):
        adapter._model_identity()
    assert reads["n"] == 2, f"the weights were read {reads['n']} times, not once each"
