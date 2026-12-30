"""An introduction is complete without intake; a model choice is not a fallback list."""
import asyncio

import httpx
import pytest

from runtime.studio_store import StudioStore
from studio import agent


@pytest.fixture(autouse=True)
def clean_capacity_memory():
    agent._SATURATED_UNTIL.clear()
    yield
    agent._SATURATED_UNTIL.clear()


def run_engine(config):
    return asyncio.run(agent.CompatibleEngine()._run(
        [], [], lambda *args: {}, lambda *args: None,
        lambda *args: None, lambda: True, config))


def config():
    return {"model": "gpt-5.4-mini", "allowed_models": ["gpt-5.4-mini", "claude-sonnet-5-5"],
            "reasoning_effort": "high", "api_key": "", "engine": "compatible"}


def test_recent_capacity_failure_cannot_replace_the_selected_model(monkeypatch):
    agent._note_saturated("gpt-5.4-mini")
    asked = []

    async def complete(self, client, body, *rest):
        asked.append(body["model"])
        return "Hello", {}

    monkeypatch.setattr(agent.CompatibleEngine, "_completion", complete)
    run_engine(config())
    assert asked == ["gpt-5.4-mini"]


def test_capacity_failure_does_not_send_the_conversation_to_a_second_model(monkeypatch):
    asked = []

    async def complete(self, client, body, *rest):
        asked.append(body["model"])
        raise agent._Saturated("capacity")

    monkeypatch.setattr(agent.CompatibleEngine, "_completion", complete)
    with pytest.raises(agent._Saturated, match="No other model was used"):
        run_engine(config())
    assert asked == ["gpt-5.4-mini"]


@pytest.mark.parametrize("recovers", [True, False])
def test_timeout_retries_only_the_selected_model(monkeypatch, recovers):
    asked = []

    async def complete(self, client, body, *rest):
        asked.append(body["model"])
        if len(asked) == 1 or not recovers:
            raise httpx.ReadTimeout("stalled")
        return "Hello", {}

    monkeypatch.setattr(agent.CompatibleEngine, "_completion", complete)
    if recovers:
        run_engine(config())
    else:
        with pytest.raises(httpx.ReadTimeout, match="No other model was used"):
            run_engine(config())
    assert asked == ["gpt-5.4-mini", "gpt-5.4-mini"]


@pytest.mark.parametrize("prompt,reply", [
    ("你好你能做什么", "你好，我是 AMPilot。我能解释概念、检索证据和协助抗菌肽设计。如果你愿意，我可以介绍这些功能。"),
    ("What can you do?", "I can explain AMP concepts, retrieve evidence, and help with computational design."),
    ("MIC 是什么意思？", "MIC 是最低抑菌浓度，指在指定实验条件下抑制可见生长所需的最低浓度。"),
])
def test_an_answer_without_design_work_finishes_without_a_question_card(tmp_path, monkeypatch, prompt, reply):
    monkeypatch.setattr(agent, "model_config", config)
    store = StudioStore(tmp_path / 'qa.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, prompt, 'qa', [], model='gpt-5.4-mini')
    calls = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, settings):
            calls.append(settings['allow_model_fallback'])
            answer(reply, True)

    agent.StudioRunner(store, engine_factory=Engine).run(tid, task['id'], engine='compatible')
    state = store.snapshot(tid)
    assert calls == [False], "Ordinary introductions must not trigger a completion/research continuation"
    assert state['tasks'][-1]['status'] == 'completed'
    assert not state['questions']
    assert not state['research_items']
    assert state['messages'][-1]['text']
