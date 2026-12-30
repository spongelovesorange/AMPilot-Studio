"""A call that goes quiet is a stuck call, and waiting is the wrong response to it.

Two production turns failed on 2026-10-16 at 511 s and 540 s, both reported to the
researcher as "The model or tool connection timed out". The first had already saved a
research plan, sixteen generated candidates and a full evaluation before it died.

The event log says what happened, and it is not slowness. Over 1,892 calls, 1,861
answered with a median of 11.7 s and a maximum of 167.4 s; 31 never produced a byte.
For 21 of those 31, another call started AND finished entirely while they hung -- up to
13 of them, at an 8.9 s median. The relay was serving its other traffic in seconds while
one request sat stuck. Inside the failing turn itself, four calls answered (18.8 s,
17.3 s, 3.7 s, 62.3 s) and then two in a row produced nothing for 180 s each.

So the engine races a second request instead of only waiting on the first, and the
escalation that follows asks a genuinely different model rather than a renamed one.
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from studio.agent import CompatibleEngine
from studio.reasoning import model_family

STALL = object()


@pytest.fixture(autouse=True)
def forget_which_families_were_saturated():
    """`_SATURATED_UNTIL` is process-wide, because the relay is.

    That is right in production and leaks between tests: the walk test began asking
    gemini first because an earlier test had noted both GPT families. Cleared around
    every test in this file, so each one starts from a relay nobody has probed.
    """
    from studio import agent as agent_module
    agent_module._SATURATED_UNTIL.clear()
    yield
    agent_module._SATURATED_UNTIL.clear()


def sse(text=None, tool=None, finish="stop"):
    """One SSE frame in the shape the relay sends."""
    delta = {}
    if text is not None:
        delta["content"] = text
    if tool is not None:
        delta["tool_calls"] = [{"index": 0, "id": "call_1", "function": tool}]
    return "data: " + json.dumps({"model": "fixture", "choices": [{"delta": delta, "finish_reason": finish}]})


class _Status:
    """Marks a plan as "this request is refused with that HTTP status"."""

    def __init__(self, code):
        self.code = code


def _http(code):
    return _Status(code)


class _Response:
    def __init__(self, plan, status=200):
        if plan and isinstance(plan[0], _Status):
            plan, status = [], plan[0].code
        self._plan, self.status_code = plan, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def aiter_lines(self):
        for step in self._plan:
            if step is STALL:
                await asyncio.sleep(3600)          # never answers; cancelled by the engine
            elif isinstance(step, (int, float)):
                await asyncio.sleep(step)
            elif isinstance(step, Exception):
                raise step
            else:
                yield step


class FakeRelay:
    """Serves a different scripted plan to each successive request."""

    def __init__(self, *plans):
        self.plans, self.sent = list(plans), []

    def stream(self, method, url, headers=None, json=None):
        self.sent.append(json)
        plan = self.plans[min(len(self.sent) - 1, len(self.plans) - 1)]
        return _Response(plan)


def config(**over):
    base = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
            "base_url": "https://relay.invalid/v1", "api_key": "k",
            "hedge_after": 1.0, "first_response_timeout": 6.0,
            "stream_idle_timeout": 5.0, "request_timeout": 10.0}
    base.update(over)
    return base


def run(relay, cfg, answer=None, progress=None, body_model=None):
    engine = CompatibleEngine()
    return asyncio.run(engine._completion(
        relay, {"model": body_model or cfg["model"], "messages": [], "tools": []},
        answer or (lambda *a: None), progress or (lambda *a: None),
        lambda: True, cfg))


def test_a_stuck_first_request_is_rescued_by_the_second():
    relay = FakeRelay([STALL], [sse("Answered by the request that was not stuck")])
    notices = []
    content, _calls = run(relay, config(), progress=lambda k, d: notices.append((k, d)))

    assert content == "Answered by the request that was not stuck"
    assert len(relay.sent) == 2, "the stuck request must be joined by a second one"
    assert relay.sent[0]["messages"] == relay.sent[1]["messages"], (
        "the second request is the SAME question -- the point is a fresh connection, "
        "not a cheaper answer")
    labels = [d.get("attempt") for k, d in notices if k == "engine.request"]
    assert labels == ["primary", "hedge"]


def test_the_first_request_keeps_running_and_can_still_win():
    """It is a second attempt, not a replacement: aborting the first is what used to lose turns."""
    relay = FakeRelay([2.0, sse("The first request answered after all")], [STALL])
    content, _ = run(relay, config())
    assert content == "The first request answered after all"
    assert len(relay.sent) == 2, "the hedge did fire at 1 s"


def test_a_call_that_answers_quickly_is_never_hedged():
    """The hedge costs a real request, so it fires on the slow tail and nothing else."""
    relay = FakeRelay([sse("Prompt answer")])
    content, _ = run(relay, config())
    assert content == "Prompt answer"
    assert len(relay.sent) == 1, "one answer in under a second must not cost two requests"


def test_the_losing_stream_is_never_published_to_the_researcher():
    """Two live streams, one chat pane. Only the winner's text may reach it.

    The loser has to still be producing while the winner streams, or cancellation
    alone would end it and this would pass without the guard existing.
    """
    relay = FakeRelay(
        # the stuck one wakes up mid-answer and starts talking over the winner
        [1.3, sse("text from the request that lost the race", finish=None), 1.0,
         sse(" and kept talking")],
        [sse("winning text, ", finish=None), 0.6, sse("part two, ", finish=None),
         0.6, sse("part three"), ],
    )
    published = []
    content, _ = run(relay, config(), answer=published.append)
    assert content == "winning text, part two, part three"
    assert published, "the winner streamed, so something was published"
    assert all("lost the race" not in p for p in published), (
        f"the losing stream reached the researcher: {published}")


def test_with_both_requests_stuck_the_call_still_fails_on_its_own_deadline():
    """The hedge must not extend the wait it exists to shorten."""
    relay = FakeRelay([STALL], [STALL])
    started = asyncio.get_event_loop_policy().new_event_loop().time
    cfg = config(first_response_timeout=3.0)
    with pytest.raises(httpx.ReadTimeout):
        run(relay, cfg)
    assert len(relay.sent) == 2


def test_a_hedge_that_errors_does_not_take_down_a_healthy_first_request():
    relay = FakeRelay([2.0, sse("The first request answered")],
                      [RuntimeError("the hedge drew a 429")])
    content, _ = run(relay, config())
    assert len(relay.sent) == 2, "the hedge must actually have fired for this to mean anything"
    assert content == "The first request answered", (
        "a failure on the added request is not a failure of the call")


def test_the_hedge_can_be_turned_off():
    relay = FakeRelay([2.0, sse("Answered without any hedge")])
    content, _ = run(relay, config(hedge_after=0))
    assert content == "Answered without any hedge"
    assert len(relay.sent) == 1, "AMPILOT_MODEL_HEDGE_AFTER_SEC=0 means one request"


def test_the_logged_model_is_the_model_actually_sent():
    """These came apart once, and the log then said a retry had used the model that hung.

    The escalation sets body["model"] and leaves config["model"] alone, so the two
    differ exactly when it matters. The test makes them differ for that reason.
    """
    relay = FakeRelay([sse("Answered")])
    notices = []
    run(relay, config(), progress=lambda k, d: notices.append((k, d)),
        body_model="gpt-5-mini")
    logged = [d["model"] for k, d in notices if k == "engine.request"]
    assert relay.sent[0]["model"] == "gpt-5-mini"
    assert logged == ["gpt-5-mini"], (
        f"the log must name the model the request carried, not config['model']; got {logged}")


# -- the escalation after both attempts fail ---------------------------------------

def test_a_dated_snapshot_is_not_a_different_model():
    assert model_family("gpt-5.4-mini-2026-03-17") == "gpt-5.4-mini"
    assert model_family("gpt-5.4-mini") == "gpt-5.4-mini"
    assert model_family("gpt-5-mini") != model_family("gpt-5.4-mini")
    assert model_family(None) == ""


def test_the_fallback_skips_a_renamed_copy_of_the_model_that_just_hung(monkeypatch):
    """The live failure: it "switched" to the dated snapshot and hung another 180 s."""
    models = []

    async def complete(self, client, body, answer, progress, active, cfg):
        models.append(body["model"])
        if len(models) == 1:
            cfg["_timeout_published"] = False
            raise httpx.ReadTimeout("hung")
        return "Delivered by a genuinely different model", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini-2026-03-17", "gpt-5.4-mini", "gpt-5-mini"]}
    asyncio.run(CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))

    assert models == ["gpt-5.4-mini", "gpt-5-mini"], (
        f"the fallback must cross model families, not pick a synonym; got {models}")


# -- the relay saying "no capacity", which used to end the turn -------------------

def test_a_saturated_relay_is_retried_on_another_model_instead_of_ending_the_turn(monkeypatch):
    """Measured live: HTTP 429 "上游模型 ... 负载已饱和", then 200 in 3.2 s twenty seconds later.

    The turn used to die here and tell the researcher their account was rate-limited,
    which is neither what the relay said nor what was wrong.
    """
    from studio import agent as agent_module

    relay = FakeRelay([_http(429)], [sse("Answered by the model that had capacity")])
    seen = []
    cfg = config(allowed_models=["gpt-5.4-mini", "gpt-5.4-mini-2026-03-17", "gpt-5-mini"])

    async def completion(self, client, body, *rest):
        seen.append(body["model"])
        return await original(self, relay, body, *rest)

    original = agent_module.CompatibleEngine._completion
    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", completion)
    notices = []
    asyncio.run(agent_module.CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None,
        lambda k, d: notices.append((k, d)), lambda: True, cfg))

    assert seen == ["gpt-5.4-mini", "gpt-5-mini"], (
        f"a 429 must be retried on a different model family, not end the turn; got {seen}")
    said = " ".join(json.dumps(d, ensure_ascii=False) for _, d in notices)
    assert "no capacity" in said, "the researcher is told what the relay actually said"


def test_saturation_does_not_lower_the_reasoning_effort(monkeypatch):
    """A full upstream pool has nothing to do with how hard the model was asked to think."""
    efforts = []

    async def complete(self, client, body, answer, progress, active, cfg):
        efforts.append(cfg.get("reasoning_effort"))
        if len(efforts) == 1:
            raise __import__("studio.agent", fromlist=["_Saturated"])._Saturated("no capacity")
        return "Answered", {}

    monkeypatch.setattr(CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini", "gpt-5-mini"]}
    asyncio.run(CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))
    assert efforts == ["high", "high"], (
        f"a stall drops the effort because the window went into reasoning; saturation must "
        f"not, or the researcher silently gets a weaker answer for the relay's problem; got {efforts}")


def test_a_refused_key_or_an_oversized_context_is_still_final():
    """Not every 4xx is worth a second attempt: these are exactly as wrong twice.

    `_Saturated` subclasses RuntimeError, so asserting the base class cannot tell the
    retryable case from the final one. The type is what is actually being checked.
    """
    from studio.agent import _Saturated

    for status in (400, 401, 403):
        relay = FakeRelay([_http(status)], [sse("should never be reached")])
        with pytest.raises(RuntimeError) as raised:
            run(relay, config())
        assert not isinstance(raised.value, _Saturated), (
            f"HTTP {status} must stay final: a context that is too large and a key that is "
            f"refused do not become right on a second attempt")

    for status in (429, 500, 503):
        relay = FakeRelay([_http(status)], [sse("should never be reached")])
        with pytest.raises(_Saturated):
            run(relay, config())


def test_one_turn_cannot_double_its_own_traffic_with_hedges(monkeypatch):
    """Stalls arrive in clusters, so without a cap every call in a bad window hedges.

    That would add the most load exactly when the relay has the least to give -- and
    this relay saturates for real, which is the 429 the test above covers.
    """
    from studio import agent as agent_module

    monkeypatch.setattr(agent_module, "_HEDGES_PER_TURN", 2)
    cfg = config()
    requests = []
    for call in range(4):
        relay = FakeRelay([1.5, sse(f"answer {call}")], [STALL])
        asyncio.run(agent_module.CompatibleEngine()._completion(
            relay, {"model": cfg["model"], "messages": [], "tools": []},
            lambda *a: None, lambda *a: None, lambda: True, cfg))
        requests.append(len(relay.sent))

    assert requests == [2, 2, 1, 1], (
        f"the first two calls may hedge and the rest may not; got {requests}")
    assert cfg["_hedges"] == 2


def test_saturation_walks_the_whole_allowed_list_instead_of_hopping_once(monkeypatch):
    """Measured 2026-10-16: both GPT families 429 for 100 s, gemini answering throughout.

    The turn died 22 s in. gpt-5.4-mini refused, the fallback hopped once to gpt-5-mini,
    that refused too, and the model that was actually up was never asked. One alternate
    is not a fallback chain -- the same mistake as treating a dated snapshot as a
    different model, one level up.
    """
    from studio import agent as agent_module

    asked = []

    async def complete(self, client, body, answer, progress, active, cfg):
        asked.append(body["model"])
        if body["model"] != "gemini-2.5-flash":
            raise agent_module._Saturated("no capacity for this model")
        return "Answered by the model that had capacity", {}

    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini-2026-03-17", "gpt-5.4-mini", "gpt-5-mini",
                              "gpt-4.1-mini", "gemini-2.5-flash"]}
    asyncio.run(agent_module.CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))

    assert asked[0] == "gpt-5.4-mini"
    assert asked[-1] == "gemini-2.5-flash", (
        f"the walk must reach the model that is up; it asked {asked}")
    assert "gpt-5.4-mini-2026-03-17" not in asked, (
        "a dated snapshot is the same upstream pool and must not cost an attempt")
    assert len(asked) == len(set(asked)), f"no family asked twice: {asked}"


def test_a_stall_still_gets_exactly_one_retry(monkeypatch):
    """Walking the list on stalls would spend the turn: each one costs the full deadline."""
    from studio import agent as agent_module

    asked = []

    async def complete(self, client, body, answer, progress, active, cfg):
        asked.append(body["model"])
        cfg["_timeout_published"] = False
        raise httpx.ReadTimeout("hung")

    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini", "gpt-5-mini", "gpt-4.1-mini", "gemini-2.5-flash"]}
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(agent_module.CompatibleEngine()._run(
            [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
            lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))
    assert len(asked) == 2, (
        f"a stall costs 180 s to discover, so it is retried once and not walked: {asked}")


def test_a_saturated_walk_that_runs_out_of_models_stops(monkeypatch):
    """Nothing left to ask is the end of it, not a loop."""
    from studio import agent as agent_module

    asked = []

    async def complete(self, client, body, answer, progress, active, cfg):
        asked.append(body["model"])
        raise agent_module._Saturated("no capacity for this model")

    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini", "gpt-5-mini"]}
    with pytest.raises(agent_module._Saturated):
        asyncio.run(agent_module.CompatibleEngine()._run(
            [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
            lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))
    assert asked == ["gpt-5.4-mini", "gpt-5-mini"], f"each family once, then stop: {asked}"


def test_a_fallback_does_not_carry_the_previous_models_parameters():
    """The live 400: `Unrecognized request argument supplied: reasoning_effort`.

    `reasoning_effort` is accepted by the GPT-5.4 family and by nothing else here, and
    `request_parameters` keys off the model. The fallback sets body["model"] and leaves
    config alone -- deliberately, so the next step starts from the configured model --
    so a request built from config reached gpt-4.1-mini carrying an argument only
    gpt-5.4-mini understands. gpt-4.1-mini answers a bare request and a 150,000-character
    one; the only thing it refused was the parameter we should not have sent.
    """
    relay = FakeRelay([sse("Answered")])
    cfg = config()                       # configured model is gpt-5.4-mini
    run(relay, cfg, body_model="gpt-4.1-mini")
    sent = relay.sent[0]

    assert sent["model"] == "gpt-4.1-mini"
    assert "reasoning_effort" not in sent, (
        "the GPT-5.4-only argument must not travel to a model that rejects it")
    assert "stream_options" not in sent, "and neither must the usage rider that goes with it"
    assert cfg["model"] == "gpt-5.4-mini", "config is untouched; only this request moved"


def test_the_configured_model_still_gets_its_own_parameters():
    relay = FakeRelay([sse("Answered")])
    run(relay, config())
    sent = relay.sent[0]
    assert sent["model"] == "gpt-5.4-mini"
    assert sent["reasoning_effort"] == "high"
    assert sent["stream_options"] == {"include_usage": True}
    assert sent["max_completion_tokens"] == 24576


def test_the_logged_effort_is_the_one_the_request_carried():
    """An instrument that reports the configured effort cannot show a fallback's."""
    relay = FakeRelay([sse("Answered")])
    notices = []
    run(relay, config(), progress=lambda k, d: notices.append((k, d)),
        body_model="gpt-4.1-mini")
    efforts = [d.get("requested_reasoning_effort") for k, d in notices if k == "engine.request"]
    assert efforts == [None], (
        f"gpt-4.1-mini was sent no reasoning_effort, so none should be logged; got {efforts}")


# -- not paying to learn the same saturation once per call -------------------------

def saturation_memory():
    """The fixture above already cleared it; this just hands the module over."""
    from studio import agent as agent_module
    return agent_module


def test_the_second_call_of_a_turn_does_not_re_probe_a_saturated_family(monkeypatch):
    """Probed every 20 s for 100 s: both GPT families 429 every round.

    Without a note, each model call pays two refusals at about 11 s to rediscover that,
    and a seventeen-call turn spends six minutes on it.
    """
    agent_module = saturation_memory()
    asked = []

    async def complete(self, client, body, answer, progress, active, cfg):
        asked.append(body["model"])
        if body["model"] != "gemini-2.5-flash":
            raise agent_module._Saturated("no capacity for this model")
        # first call asks a tool so the turn takes a second step; second one answers
        if len([m for m in asked if m == "gemini-2.5-flash"]) == 1:
            return "", {0: {"id": "1", "type": "function",
                            "function": {"name": "read_source",
                                         "arguments": json.dumps({"source_id": "s_1"})}}}
        return "Done", {}

    monkeypatch.setattr(agent_module.CompatibleEngine, "_completion", complete)
    cfg = {"allow_model_fallback": True, "model": "gpt-5.4-mini", "reasoning_effort": "high",
           "allowed_models": ["gpt-5.4-mini", "gpt-5-mini", "gemini-2.5-flash"]}
    asyncio.run(agent_module.CompatibleEngine()._run(
        [], [{"name": "read_source", "description": "r", "parameters": {"type": "object"}}],
        lambda *a: {"saved": True}, lambda *a: None, lambda *a: None, lambda: True, cfg))

    assert asked[:3] == ["gpt-5.4-mini", "gpt-5-mini", "gemini-2.5-flash"], (
        f"the first call walks and learns; got {asked}")
    assert asked[3:] == ["gemini-2.5-flash"], (
        f"the second call starts where the first one ended, not back at the top: {asked}")


def test_the_note_expires_so_capacity_coming_back_is_noticed(monkeypatch):
    agent_module = saturation_memory()
    monkeypatch.setattr(agent_module, "_SATURATION_MEMORY_SEC", 0.0)
    agent_module._note_saturated("gpt-5.4-mini")
    assert agent_module._first_model_worth_asking(
        "gpt-5.4-mini", ["gpt-5.4-mini", "gemini-2.5-flash"]) == "gpt-5.4-mini", (
        "an expired note must not keep a recovered model out")


def test_a_note_on_every_family_does_not_starve_the_turn(monkeypatch):
    """Being wrong in the stale direction costs one 429. Having nothing to ask costs the turn."""
    agent_module = saturation_memory()
    for model in ("gpt-5.4-mini", "gpt-5-mini", "gemini-2.5-flash"):
        agent_module._note_saturated(model)
    assert agent_module._first_model_worth_asking(
        "gpt-5.4-mini", ["gpt-5.4-mini", "gpt-5-mini", "gemini-2.5-flash"]) == "gpt-5.4-mini"


def test_a_dated_snapshot_shares_its_familys_note(monkeypatch):
    agent_module = saturation_memory()
    agent_module._note_saturated("gpt-5.4-mini-2026-03-17")
    assert agent_module._first_model_worth_asking(
        "gpt-5.4-mini", ["gpt-5.4-mini", "gemini-2.5-flash"]) == "gemini-2.5-flash", (
        "one model, one queue: a refusal by either name is a refusal by both")


def test_the_output_limit_parameter_follows_the_endpoint_the_request_goes_to(tmp_path, monkeypatch):
    """`request_parameters` picks max_completion_tokens or max_tokens from the base_url.

    A request routed to a second provider was shaped by the FIRST provider's URL,
    because the target it was built from carried config's base_url. Same mistake as
    deriving the model's parameters from config, one field over, shipped by the same
    commit that introduced `model@endpoint`.

    This drives `_completion` and reads what actually went on the wire. An earlier
    version of this test called `request_parameters` directly, which proves that
    function right and says nothing about whether `_completion` hands it the endpoint
    -- it passed with the fix reverted.
    """
    # The mock relay still reserves a limited-mode request. Keep that accounting
    # inside the test instead of depending on the running site's daily usage.
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path / "runtime"))
    relay = FakeRelay([sse("Answered")])
    # `limited` is what makes an output cap be sent at all for a model outside the
    # GPT-5.4 family; without it neither name appears and the test proves nothing.
    cfg = config(model="gpt-4.1-mini", limited=True,
                 base_url="https://api.openai.com/v1",
                 endpoints={"other": {"base_url": "https://not-openai.invalid/v1",
                                      "api_key": "k"}})
    run(relay, cfg, body_model="gpt-4.1-mini@other")
    sent = relay.sent[0]

    assert sent["model"] == "gpt-4.1-mini", "the suffix is ours and never goes on the wire"
    assert "max_tokens" in sent, (
        "this request went to a non-OpenAI endpoint, so it takes max_tokens; sending "
        "max_completion_tokens is how a fallback reaches a working provider and is "
        "refused by it")
    assert "max_completion_tokens" not in sent

