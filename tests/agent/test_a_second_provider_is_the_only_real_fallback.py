"""Walking five models inside one empty pool finds nothing.

Measured on the configured relay with raw HTTP on 2026-10-17, no application code
involved: gpt-5.4-mini, gpt-5-mini and gpt-6-luna all returned

    Upstream model <name> in group default is overloaded, please try again later!

within seconds of each other, while two other models on the same key answered in under
three seconds. The models are not the thing that runs out -- the provider's pool for a
group is. Until this change `base_url` and `api_key` were single global values, so the
fallback crossed models and never crossed providers, which is the one move that can
help when a pool is empty.

`AMPILOT_ENDPOINT_<NAME>_BASE_URL` and `_API_KEY` define an endpoint; an allowed model
written `gpt-5-mini@backup` is sent there. Two variables and one suffix, no code.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from runtime.model_config import endpoints_from_environment, split_endpoint
from studio.reasoning import model_family, upstream_pool


def test_a_suffix_names_an_endpoint_and_never_reaches_the_provider():
    assert split_endpoint("gpt-5-mini@backup") == ("gpt-5-mini", "backup")
    assert split_endpoint("gpt-5-mini") == ("gpt-5-mini", "")


def test_the_same_model_at_two_providers_is_two_pools_and_one_family():
    assert model_family("gpt-5.4-mini@backup") == model_family("gpt-5.4-mini")
    assert upstream_pool("gpt-5.4-mini@backup") != upstream_pool("gpt-5.4-mini")


def test_a_dated_snapshot_is_one_pool_with_its_model():
    assert upstream_pool("gpt-5.4-mini-2026-03-17") == upstream_pool("gpt-5.4-mini")


def test_an_endpoint_needs_both_halves_or_it_is_not_offered():
    """A request sent to one provider carrying another's key is a credential leak."""
    assert endpoints_from_environment(lambda: {
        "AMPILOT_ENDPOINT_BACKUP_BASE_URL": "https://b.invalid/v1"}) == {}
    assert endpoints_from_environment(lambda: {
        "AMPILOT_ENDPOINT_BACKUP_API_KEY": "k"}) == {}
    assert endpoints_from_environment(lambda: {
        "AMPILOT_ENDPOINT_BACKUP_BASE_URL": "https://b.invalid/v1",
        "AMPILOT_ENDPOINT_BACKUP_API_KEY": "k",
    }) == {"backup": {"base_url": "https://b.invalid/v1", "api_key": "k"}}


def test_a_saturated_provider_does_not_block_the_same_model_elsewhere(monkeypatch):
    """The whole point: the first provider's pool is empty, the second one answers."""
    from studio import agent as agent_module

    agent_module._SATURATED_UNTIL.clear()
    reached = []

    async def complete(self, client, body, answer, progress, active, cfg):
        reached.append(body["model"])
        if not body["model"].endswith("@backup"):
            raise agent_module._Saturated("no capacity for this model")
        return "Answered by the other provider", {}

    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini", "gpt-5-mini", "gpt-5.4-mini@backup"],
           "endpoints": {"backup": {"base_url": "https://b.invalid/v1", "api_key": "k"}}}
    asyncio.run(agent_module.CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))

    assert reached[-1] == "gpt-5.4-mini@backup", (
        f"the walk has to reach the second provider; it asked {reached}")
    assert "gpt-5.4-mini" in reached, "and it still tries the configured one first"
    agent_module._SATURATED_UNTIL.clear()


def test_the_saturation_note_is_per_provider(monkeypatch):
    from studio import agent as agent_module

    agent_module._SATURATED_UNTIL.clear()
    agent_module._note_saturated("gpt-5.4-mini")
    assert agent_module._first_model_worth_asking(
        "gpt-5.4-mini", ["gpt-5.4-mini", "gpt-5.4-mini@backup"]) == "gpt-5.4-mini@backup", (
        "one provider being out of capacity says nothing about another's pool")
    agent_module._SATURATED_UNTIL.clear()
