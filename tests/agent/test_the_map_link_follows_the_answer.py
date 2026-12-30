"""The construct map is linked when the answer points at it, and not otherwise.

A live run designed one construct and then carried its plasmid map into every turn that
followed: two formulation turns, the handoff, and an answer about which endpoints are still
blank. None of them were about the construct. The rule repaired a missing link by falling
back to every openable map whenever it could not tell which one the answer meant, and an
answer that means none of them takes that same path.
"""
import re

from studio.agent import POINTS_AT_A_MAP

TAIL = re.compile(r"(?<!\d)008(?!\d)")


def linked(answer: str) -> bool:
    """The rule's own shape: does it point at a map at all, and only then, which one."""
    return bool(POINTS_AT_A_MAP.search(answer))


def test_an_answer_that_names_the_candidate_and_its_map_gets_the_link():
    assert linked("我已经把 AMP-528cec-008 和 1S 连起来，构建图也已生成。")
    assert linked("- **013 构建预览**：打开 013 的序列地图")


def test_an_answer_that_names_a_map_without_a_candidate_gets_the_link():
    assert linked("我已经把可打开的参考骨架图给你了。")
    assert linked("The construct preview is saved.")


def test_a_formulation_answer_does_not_carry_the_construct_map():
    assert not linked("冻干粉主路线已经定了。下一步先比 trehalose-only 和 trehalose + 少量 mannitol。")


def test_an_answer_about_blank_endpoints_does_not_carry_it_either():
    assert not linked("按有没有实测数据来算，这批真正空白的是实测 MIC、实测溶血、盐条件下活性。")


def test_a_handoff_answer_does_not_carry_it():
    assert not linked("已整理成交接文档：首位决策总结与交接。里面把你定下来的几条主线合在一起了。")


def test_naming_the_candidate_is_not_the_same_as_pointing_at_its_map():
    """A construct is named after the candidate it carries, so the number alone proves nothing.

    A live run answering which endpoints are blank ended "先补 008 / 012 / 013 的实测 MIC"
    and had the plasmid map appended to it, because 008 is also the construct's tail.
    """
    assert TAIL.search("结论：先补 008 / 012 / 013 的实测 MIC；溶血和稳定性暂时先留空。")
    assert not linked("结论：先补 008 / 012 / 013 的实测 MIC；溶血和稳定性暂时先留空。")
