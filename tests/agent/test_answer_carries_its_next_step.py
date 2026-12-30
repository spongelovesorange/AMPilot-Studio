"""A dead link and a conversation that stops without saying what follows.

A run generated, evaluated, shortlisted and opened a vector map, then published
"[打开 1S 参考载体图](document:undefined)" -- a link a researcher clicked and got nothing -- and
closed on "当前这条路线我先按简单液体继续记着" with no question, no proposal and no next move.
What came next was computed and sitting in a panel above the conversation.
"""
import pathlib, sys

from studio.reports import flatten_dead_links


def test_a_marker_naming_something_this_research_does_not_hold_loses_its_link():
    held = {"artifact_real", "file_real"}
    # The exact link that was published.
    assert flatten_dead_links("[打开 1S 参考载体图](document:undefined)", held) == "打开 1S 参考载体图"
    assert flatten_dead_links("[看这份](document:artifact_ghost)", held) == "看这份"


def test_a_real_marker_and_an_external_url_are_untouched():
    held = {"artifact_real", "s_abc123"}
    for text in ("[看这份](document:artifact_real)", "[论文](https://example.org/x)",
                 "[来源](source:s_abc123)"):
        assert flatten_dead_links(text, held) == text


def test_without_a_known_set_the_old_behaviour_is_unchanged():
    """Callers that cannot supply the ids must not start losing real links."""
    assert flatten_dead_links("[打开](document:undefined)") == "[打开](document:undefined)"


def step_named(answer, *, zh=True, done=("generation", "characterization"), pending=False, gap=False):
    """The append as the publication path applies it."""
    from studio.next_step import next_step
    from studio.pipeline import STAGES
    stages = [{"key": s.key, "name_zh": s.name_zh, "name_en": s.name_en, "gives_zh": s.gives_zh,
               "gives_en": s.gives_en, "done": s.key in done, "applicable": True,
               "not_applicable_because": "", "evidence": "", "needed_for_handoff": s.needed_for_handoff}
              for s in STAGES]
    return next_step({}, stages, chinese=zh)


def test_the_step_carries_both_languages():
    """An English answer was appended "**Next** is 场景与目标", because the snapshot computes
    this once and in Chinese."""
    step = step_named("")
    assert step["name_zh"] and step["name_en"]
    assert step["name_zh"] != step["name_en"]
    assert step["gives_zh"] and step["gives_en"]
