"""The check that stops an unsupported claim had one model, and that model was down.

Measured on 2026-10-17: the relay's upstream pool for the GPT-5 family was saturated for
hours. The research engine walked to another family and kept working. The pre-publication
claim review did not -- it is configured separately and its chain held exactly one model,
so every turn published with the notice "the evidence check could not start". That notice
is honest, and it is not the same as having been checked.

Two faults, one on top of the other. `reviewer_model_chain` raised IndexError on the only
path that reaches it -- a deployment that names no reviewer variable, which is this one --
because the default was appended to a list that was then indexed against a three-entry
tuple of variable names. The caller catches everything and falls back to a single model,
so the chain never existed and nothing went red.
"""
from __future__ import annotations

import pytest

from runtime.model_config import DEFAULT_REVIEW_MODEL, reviewer_model_chain

SOURCES = ("AEGIS_REVIEWER_MODEL", "AEGIS_CHAT_MODEL", "AEGIS_REASONING_MODEL",
           "AEGIS_REVIEWER_FALLBACKS", "AMPILOT_ALLOWED_MODELS")


@pytest.fixture
def bare(monkeypatch):
    for name in SOURCES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_a_deployment_that_names_no_reviewer_gets_a_chain_and_not_an_exception(bare):
    """This is the configuration in production, and it used to raise IndexError."""
    assert reviewer_model_chain() == [DEFAULT_REVIEW_MODEL]


def test_the_review_can_reach_every_model_the_engine_is_allowed(bare):
    bare.setenv("AMPILOT_ALLOWED_MODELS", "gpt-5.4-mini,claude-sonnet-5-5,glm-5.3")
    chain = reviewer_model_chain()
    assert chain[0] == DEFAULT_REVIEW_MODEL, "the configured reviewer is still tried first"
    assert "claude-sonnet-5-5" in chain and "glm-5.3" in chain, (
        "with one model the review goes dark whenever that model's pool is full; anything "
        "the engine researches with can read a draft for contradictions")


def test_an_explicit_reviewer_still_leads(bare):
    bare.setenv("AEGIS_REVIEWER_MODEL", "claude-opus-4-7")
    bare.setenv("AMPILOT_ALLOWED_MODELS", "gpt-5.4-mini,glm-5.3")
    chain = reviewer_model_chain()
    assert chain[0] == "claude-opus-4-7"
    assert "glm-5.3" in chain


def test_no_model_appears_twice(bare):
    bare.setenv("AEGIS_REVIEWER_MODEL", "glm-5.3")
    bare.setenv("AMPILOT_ALLOWED_MODELS", "glm-5.3,glm-5.3,claude-sonnet-5-5")
    chain = reviewer_model_chain()
    assert chain == sorted(set(chain), key=chain.index)
    assert chain.count("glm-5.3") == 1, "re-asking a model that just failed buys nothing"
