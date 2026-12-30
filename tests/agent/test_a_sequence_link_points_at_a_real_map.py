"""A sequence link in the prose is checked against what the thread actually holds.

A live run answered "打开构建图在[这里](/#sequence/<thread>/file_...d4db161)" while the saved
attachment was file_...4b2e8aef. The id differed in its last eight characters and had never
existed, so the embed fetched a 404 and the reader was shown "这张序列图没能载入" where the map
should have been. What failed was the link, not the map.

Ids are saved state. The model's prose is not.
"""
import re

THREAD = "thread_29ce44bbac6c4297b20f"
REAL = "file_1e4861ab38064b2e8aef"
INVENTED = "file_1e4861ab38064d4db161"

LINK = re.compile(r"\[([^\]]*)\]\(/#sequence/" + re.escape(THREAD) + r"/([a-z]+_[a-f0-9]+)(\?[^)]*)?\)")


def repair(answer: str, known: set, maps: list) -> str:
    """The rule's own shape."""
    bad = [m for m in LINK.finditer(answer) if m.group(2) not in known]
    for m in reversed(bad):
        replacement = (f"[{m.group(1)}](/#sequence/{THREAD}/{maps[0]})" if len(maps) == 1
                       else m.group(1))
        answer = answer[:m.start()] + replacement + answer[m.end():]
    return answer


def test_an_invented_id_is_pointed_at_the_one_map_the_turn_has():
    out = repair(f"构建图在[这里](/#sequence/{THREAD}/{INVENTED})。", {REAL}, [REAL])
    assert REAL in out and INVENTED not in out
    assert "这里" in out, "the sentence still reads"


def test_a_real_id_is_left_alone():
    answer = f"构建图在[这里](/#sequence/{THREAD}/{REAL})。"
    assert repair(answer, {REAL}, [REAL]) == answer


def test_with_no_single_map_to_mean_the_link_is_unwrapped_not_left_dangling():
    out = repair(f"见[这里](/#sequence/{THREAD}/{INVENTED})。", {REAL, "file_other"},
                 [REAL, "file_other"])
    assert "#sequence/" not in out
    assert "见这里。" == out


def test_the_text_of_every_other_link_is_untouched():
    answer = f"见[文档](document:artifact_1)和[图](/#sequence/{THREAD}/{REAL})。"
    assert repair(answer, {REAL}, [REAL]) == answer
