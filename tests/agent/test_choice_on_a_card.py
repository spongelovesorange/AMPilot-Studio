"""Clicking an option is the choice. The words inside it are not a second test of intent.

A researcher answered "A. 3 条核心面板" on a card whose option read "002 + 006 + 001。最省样品…".
Nothing resolved, so the system held that they had chosen nothing -- and three turns later
refused to design the expression construct they had asked for in their first message,
because "which peptides get synthesised is their decision". They had made it, on a card.

Two independent causes, either of which was enough:

  The option carried no choosing word. That rule exists for free prose, where "005 为什么这么
  弱" must not count as picking 005. On an option the researcher selected, the choice is
  already established by the act of selecting it.

  After a second batch every short number is ambiguous -- 002 ends both AMP-ecbdc9-002 and
  AMP-26b5b9-002 -- so nothing was unique and nothing resolved. Regenerating and then choosing
  is the ordinary way this goes.
"""
from __future__ import annotations

import pytest

from studio.input_needs import _short_forms, researcher_chose_candidates

FIRST = [f"AMP-ecbdc9-{n:03d}" for n in range(1, 17)]
SECOND = [f"AMP-26b5b9-{n:03d}" for n in range(1, 17)]
BOTH = FIRST + SECOND


def card(response, description, context=""):
    return {"research_items": [{"kind": "evaluation", "candidate_ids": FIRST},
                               {"kind": "evaluation", "candidate_ids": SECOND}],
            "questions": [{"status": "answered", "response": response,
                           "title": "首轮实测要先上哪一个候选面板？",
                           "payload": {"decision_context": context,
                                       "options": [{"label": response, "description": description},
                                                   {"label": "C. 8 条全上", "description": "全部进首轮。"}]}}],
            "decisions": [], "messages": [], "candidate_dispositions": []}


def test_an_option_without_a_choosing_word_still_counts_as_choosing():
    snapshot = card("A. 3 条核心面板", "002 + 006 + 001。最省样品。",
                    context="AMP-26b5b9-002 的 selectivity 最高，AMP-26b5b9-006 邻居最强，AMP-26b5b9-001 做对照。")
    assert researcher_chose_candidates(snapshot) == {
        "AMP-26b5b9-002", "AMP-26b5b9-006", "AMP-26b5b9-001"}


def test_the_batch_under_discussion_settles_an_ambiguous_number():
    """002 ends both batches; the card names this one in full above the options."""
    snapshot = card("A. 3 条核心面板", "002 + 006 + 001。",
                    context="AMP-26b5b9-002、AMP-26b5b9-006、AMP-26b5b9-001")
    chosen = researcher_chose_candidates(snapshot)
    assert all(cid.startswith("AMP-26b5b9-") for cid in chosen)
    assert not any(cid.startswith("AMP-ecbdc9-") for cid in chosen)


def test_an_ambiguous_number_with_nothing_to_settle_it_still_resolves_to_nothing():
    """Guessing a batch is worse than reporting no choice: it would send the wrong peptide."""
    snapshot = card("A. 3 条核心面板", "002 + 006 + 001。", context="")
    assert researcher_chose_candidates(snapshot) == set()


def test_free_prose_still_needs_a_choosing_word():
    """A question about a candidate is not a choice of it."""
    assert _short_forms("005 为什么这么弱？", SECOND) == set()
    assert _short_forms("就用 005 继续", SECOND) == {"AMP-26b5b9-005"}


def test_a_quantity_is_never_read_as_a_candidate():
    assert _short_forms("直接开跑 16 条，12–24 aa", SECOND, choosing_is_established=True) == set()


@pytest.mark.parametrize('description', [
    'Generate and evaluate 16 exploratory peptides; keep coating selection unresolved.',
    '16 short linear peptides, 12–20 residues, no cysteine.',
    'Compare 16 candidates before choosing two.',
    'Generate 16 new short peptide sequences.',
])
def test_an_english_generation_confirmation_does_not_select_candidate_016(description):
    snapshot = card('Use this exploratory brief', description)
    snapshot['research_items'] = [{'kind': 'evaluation', 'candidate_ids': SECOND}]
    snapshot['questions'][0]['title'] = 'Shall I use this exploratory generation brief?'
    snapshot['questions'][0]['payload']['design_brief'] = {'batch_size': 16}
    snapshot['messages'] = [{'role': 'user', 'text': 'Use this exploratory brief'}]
    assert researcher_chose_candidates(snapshot) == set()


def test_zero_padded_identity_still_selects_the_named_peptide():
    assert _short_forms('Use 016 for peptide synthesis', SECOND) == {'AMP-26b5b9-016'}


def test_choosing_is_established_does_not_widen_what_counts_as_a_number():
    """Dropping the choosing word must not also drop the quantity guard."""
    picked = _short_forms("A. 3 条核心面板 002 + 006 + 001。", BOTH,
                          choosing_is_established=True, prefer=set(SECOND))
    assert picked == {"AMP-26b5b9-002", "AMP-26b5b9-006", "AMP-26b5b9-001"}
    assert "AMP-26b5b9-003" not in picked
