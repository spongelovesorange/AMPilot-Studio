"""Two things a researcher stated that the software then did not carry.

They wrote "手上有pET-28a和pET-32a两个载体" and were handed a construct on a reference
backbone called 1S. And they wrote "最后要能直接拿去下单做基因合成", after which a design
brief listed deliverables as candidates and evaluation only, on a card whose question was
which of three routes to take.
"""
from __future__ import annotations

import pytest

from studio.reports import _vectors_the_researcher_named
from studio.tools import StudioTools


class Snapshot:
    def __init__(self, texts):
        self.texts = texts

    def snapshot(self, thread_id):
        return {"messages": [{"role": "user", "text": t} for t in self.texts]}


@pytest.mark.parametrize("text,expected", [
    ("手上有pET-28a和pET-32a两个载体", ["pET-28a", "pET-32a"]),
    ("we have pET-22b(+) on the bench", ["pET-22b(+)"]),
    ("想在大肠杆菌里表达，不外包合成", []),
])
def test_vectors_the_researcher_named_survive_a_chinese_sentence(text, expected):
    """No \\b before the name: a vector written straight after a CJK character has no word
    boundary there, and 手上有pET-28a is how this is written."""
    assert _vectors_the_researcher_named(Snapshot([text]), "t") == expected


class Tools(StudioTools):
    def __init__(self):  # noqa: D107 -- only the message reader is exercised
        pass


@pytest.mark.parametrize("said,expected", [
    ("最后要能直接拿去下单做基因合成", {"interactive_map"}),
    ("半年内要做小鼠腹腔感染模型", {"formulation"}),
    ("我要一份报告发给导师", {"illustrated_report"}),
    ("先给我几条序列看看", {"candidates"}),
])
def test_what_the_researcher_asked_for_is_read_from_their_own_words(said, expected):
    tools = Tools()
    assert expected <= tools._deliverables_the_researcher_named(Snapshot([said]).snapshot("t"))


def test_an_assistant_turn_does_not_add_deliverables():
    """Only their messages count. The brief is the model's, and so is its prose."""
    tools = Tools()
    snapshot = {"messages": [{"role": "assistant", "text": "后面我们还要做质粒构建图和制剂方案。"}]}
    assert tools._deliverables_the_researcher_named(snapshot) == set()
