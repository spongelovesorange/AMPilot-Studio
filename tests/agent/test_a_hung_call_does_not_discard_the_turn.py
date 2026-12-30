"""One model call that never answers used to throw away everything the turn had done.

Measured on a real run through the interface, not reasoned about. A researcher asked for a
first candidate batch against carbapenem-resistant Pseudomonas aeruginosa; the turn framed
the work, asked two questions, generated the batch -- TC-SRF accepted 15 of 16, AMP-Select
evaluated all 16, the milestone was saved -- and then one request sat for 180 seconds without
a single byte. The whole turn was reported as "The model or tool connection timed out." Five
and a half minutes of completed work was kept on disk and the turn was not, which is the
wrong half to keep.

The engine already retried a completion that came back EMPTY. It did not retry one that
never came back at all, so the cheaper failure was handled and the expensive one was not.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from studio.agent import CompatibleEngine

TOOLS = [{"name": "read_source", "description": "read", "parameters": {"type": "object"}}]


def _drive(engine, config, answer=None, progress=None):
    return asyncio.run(engine._run(
        [], TOOLS, lambda *a: {"saved": True},
        answer or (lambda *a: None), progress or (lambda *a: None),
        lambda: True, config))


def test_a_call_that_never_answers_is_retried_once_at_lower_effort(monkeypatch):
    attempts = []
    efforts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        efforts.append(config.get("reasoning_effort"))
        if len(attempts) == 1:
            config["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        return "Delivered after the retry", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    notices = []
    config = {"model": "fixture", "reasoning_effort": "high"}
    _drive(CompatibleEngine(), config, progress=lambda kind, data: notices.append((kind, data)))

    assert len(attempts) == 2, "a hung call must be retried exactly once, not zero or twice"
    assert efforts == ["high", "medium"], (
        "the retry steps the reasoning effort down once, the same move "
        "claim_review.retry_unavailable_review makes for the same reason")
    assert config.get("reasoning_effort") == "high", (
        "and the effort is restored afterwards, so one slow call does not quietly re-grade "
        "the rest of the turn")
    said = " ".join(json.dumps(d, ensure_ascii=False) for _, d in notices)
    assert "Retrying once" in said, "the researcher is told, rather than watching a silent gap"


def test_a_call_that_already_published_text_is_not_retried(monkeypatch):
    """`answer(content)` streams the accumulating text, so a retry would overwrite it."""
    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        answer("The first half of a sentence the researcher is already reading")
        config["_timeout_published"] = True
        raise httpx.ReadTimeout("hung after publishing")

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    with pytest.raises(httpx.ReadTimeout):
        _drive(CompatibleEngine(), {"model": "fixture", "reasoning_effort": "high"})
    assert len(attempts) == 1, (
        "retrying here would replace text mid-sentence; this case still fails as before")


def test_a_second_timeout_is_not_retried_again(monkeypatch):
    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        config["_timeout_published"] = False
        raise httpx.ReadTimeout("hung twice")

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    with pytest.raises(httpx.ReadTimeout):
        _drive(CompatibleEngine(), {"model": "fixture", "reasoning_effort": "high"})
    assert len(attempts) == 2, "one retry, then the failure is the researcher's to see"


def test_the_empty_response_retry_still_works(monkeypatch):
    """The cheaper failure the engine already handled must not regress."""
    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        if len(attempts) == 1:
            return "", {}
        return "Delivered on the second attempt", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    notices = []
    _drive(CompatibleEngine(), {"model": "fixture"},
           progress=lambda kind, data: notices.append((kind, data)))
    assert len(attempts) == 2
    said = " ".join(json.dumps(d, ensure_ascii=False) for _, d in notices)
    assert "empty response" in said


def test_no_reasoning_effort_configured_leaves_the_key_absent(monkeypatch):
    """A retry must not invent a setting the caller never had."""
    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        if len(attempts) == 1:
            config["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        return "Delivered", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    config = {"model": "fixture"}
    _drive(CompatibleEngine(), config)
    assert len(attempts) == 2
    assert "reasoning_effort" not in config, (
        "the key was absent before the retry and must be absent after it")
    assert "_timeout_published" not in config, "the internal flag does not leak into config"


def test_the_retry_moves_to_the_next_allowed_model_for_that_call_only(monkeypatch):
    """A model that has just failed to answer is not the one to ask again.

    Measured against the configured relay on the same 26,000-character prompt, in two
    different hours: gpt-5.4-mini answered 4 of 6 (4.6-64.5 s) and then 2 of 6, hanging
    outright the rest; gpt-5-mini answered 4 of 4 at 11-21 s. The relay's capacity for the
    stronger model varies by hour, so neither a static fast model nor a static slow one is
    right. The default stays the strongest model and the fallback is used only after that
    model has actually failed on this call.

    Falling back costs fluency, not integrity. Every gate that decides what may be claimed
    runs on the tool call rather than on which model composed it, so a weaker model meets
    exactly the same refusals -- in a measured run it met them 24 times.
    """
    models = []

    async def complete(self, client, body, answer, progress, active, config):
        models.append(body["model"])
        if len(models) == 1:
            config["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        return "Delivered by the fallback", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    notices = []
    config = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
              "allowed_models": ["gpt-5.4-mini", "gpt-5-mini", "gpt-4.1-mini"]}
    _drive(CompatibleEngine(), config,
           progress=lambda kind, data: notices.append((kind, data)))

    assert models == ["gpt-5.4-mini", "gpt-5-mini"], (
        "the retry asks the NEXT allowed model, not the one that just hung")
    said = " ".join(json.dumps(d, ensure_ascii=False) for _, d in notices)
    assert "gpt-5-mini" in said, (
        "the researcher is told which model answered; a silent swap is a provenance hole")
    assert config["model"] == "gpt-5.4-mini", (
        "and the configured model is untouched, so the next step starts from it again")


def test_the_fallback_does_not_persist_into_the_next_step_of_the_turn(monkeypatch):
    """One bad minute on the relay must not downgrade the whole piece of research."""
    models = []

    async def complete(self, client, body, answer, progress, active, config):
        models.append(body["model"])
        if len(models) == 1:
            config["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        if len(models) == 2:
            # the fallback answers with a tool call, so the turn takes another step
            return "", {0: {"id": "1", "type": "function",
                            "function": {"name": "read_source",
                                         "arguments": json.dumps({"source_id": "s_1"})}}}
        return "Done", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    config = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
              "allowed_models": ["gpt-5.4-mini", "gpt-5-mini"]}
    _drive(CompatibleEngine(), config)
    assert models == ["gpt-5.4-mini", "gpt-5-mini", "gpt-5.4-mini"], (
        f"the third call must go back to the configured model, got {models}")


def test_with_no_other_model_allowed_the_retry_still_happens(monkeypatch):
    """A single-model deployment keeps the retry; it just cannot change who it asks."""
    models = []

    async def complete(self, client, body, answer, progress, active, config):
        models.append(body["model"])
        if len(models) == 1:
            config["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        return "Delivered", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    _drive(CompatibleEngine(), {"model": "only-one", "allowed_models": ["only-one"]})
    assert models == ["only-one", "only-one"]


def test_a_stream_that_ends_early_is_retried_rather_than_failing_the_turn(monkeypatch):
    """The same wrong half, kept again, by a failure that fell straight through this handler.

    Measured on a live English run: 16 candidates generated, evaluated and saved, five stages
    closed, and then one request's stream stopped after 26 seconds with finish_reason null.
    StreamFailure("incomplete_stream") was not caught here, so all of it was reported as a
    failed turn with a Retry button for the researcher to press.

    It is the cheapest failure in this handler to decide on: the frames stopped arriving, so
    no tool call ran, nothing was published, and the request is unchanged. Asking again has
    no side effect to weigh.
    """
    from studio.stream_integrity import StreamFailure

    attempts, efforts = [], []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        efforts.append(config.get("reasoning_effort"))
        if len(attempts) == 1:
            config["_timeout_published"] = False
            raise StreamFailure("incomplete_stream")
        return "Delivered after the retry", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    notices = []
    config = {"model": "fixture", "reasoning_effort": "high"}
    _drive(CompatibleEngine(), config, progress=lambda kind, data: notices.append((kind, data)))

    assert len(attempts) == 2, "a broken stream is retried once, not left to end the turn"
    assert efforts == ["high", "high"], (
        "and the effort is left alone: a stream that stopped arriving says nothing about the "
        "reasoning, so the researcher keeps the answer quality they asked for")
    said = " ".join(json.dumps(d, ensure_ascii=False) for _, d in notices)
    assert "ended early" in said and "no tool call ran" in said, (
        "the researcher is told what happened, in terms of what it cost them")


def test_a_malformed_stream_is_not_retried(monkeypatch):
    """A relay that answered badly will answer badly again. Repeating it is how a loop starts."""
    from studio.stream_integrity import StreamFailure

    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        config["_timeout_published"] = False
        raise StreamFailure()  # the default outcome: an invalid or unsupported response

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    with pytest.raises(StreamFailure):
        _drive(CompatibleEngine(), {"model": "fixture"})
    assert len(attempts) == 1


def test_a_broken_stream_after_publishing_is_not_retried(monkeypatch):
    """Same reason as the hung call: a retry would overwrite what they are already reading."""
    from studio.stream_integrity import StreamFailure

    attempts = []

    async def complete(self, client, body, answer, progress, active, config):
        attempts.append(1)
        answer("The first half of a sentence the researcher is already reading")
        config["_timeout_published"] = True
        raise StreamFailure("incomplete_stream")

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    with pytest.raises(StreamFailure):
        _drive(CompatibleEngine(), {"model": "fixture"})
    assert len(attempts) == 1
