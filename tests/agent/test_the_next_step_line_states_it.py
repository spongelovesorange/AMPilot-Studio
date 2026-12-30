"""The sentence naming what comes next must not ask permission for it.

A researcher chose a panel -- 012 + 015 + 009 -- and the turn closed with

    **接下来**是「制剂方案」——做成什么剂型、它要扛住什么。要我直接往下做吗？想先改方向就说一声。

They reported it as a missing option box: a question with nothing to click. There was
none to click because the model never asked it. The server appends this line when a turn
ends without naming the step that is already computed from saved state, and it ended in a
yes/no. The answer could only be given by retyping, and they typed 继续往下.

Three things say it should not ask at all.

The step carries needs_the_researcher and it is False for this one: what computes the step
has already decided it does not need them, and the sentence asked anyway. Only screening
sets it True, and it arrives with its own question and options, which belong on a card.

ask_researcher's own description forbids asking permission to perform work already
requested.

And the literature the comment beside this code already cites. Proactive Service Agents
puts the value of a question in whether its answer moves anything: "if an answer changes
neither the belief, authorization, nor downstream action values, this pure information
value cannot be positive." The risk-tiered human-in-the-loop consensus reserves a
confirmation for irreversible or wide-scoped actions and auto-allows reversible contained
ones, to stop confirmations becoming a rubber stamp. A formulation review is reversible
and contained, and the researcher can redirect at any point without being asked to.

The same researcher had, two runs earlier, reported the opposite failure -- a turn that
did the whole pipeline without stopping. A confirmation box here would have earned both
complaints at once. What was wrong was never the missing box; it was a question that
could not be answered where it was asked.
"""
import pytest

from studio.input_needs import asked_in_prose_instead_of_on_a_card


def appended(zh=True, name="制剂方案", gives="做成什么剂型、它要扛住什么"):
    """The line as agent.py builds it, kept beside the source it mirrors."""
    return (("\n\n**接下来**是「" + name + "」" + ("——" + gives if gives else "")
             + "。想先改方向就说一声.").replace(".", "。")
            if zh else
            ("\n\n**Next** is " + name + (" -- " + gives if gives else "")
             + ". Say so if you would rather change direction first."))


def snapshot(answer):
    return {"messages": [{"role": "user", "text": "012 + 015 + 009"}],
            "questions": [], "artifacts": [], "attachments": [], "deliveries": []}


def test_it_does_not_ask_permission_to_do_the_next_step():
    line = appended()
    assert "要我直接往下做吗" not in line
    assert "Shall I go ahead" not in appended(zh=False)


def test_it_still_says_what_comes_next_and_that_they_can_redirect():
    """Removing the question must not remove the momentum or the override."""
    line = appended()
    assert "制剂方案" in line and "做成什么剂型" in line
    assert "想先改方向就说一声" in line
    english = appended(zh=False, name="Formulation", gives="the dosage form and what it has to survive")
    assert "Formulation" in english and "change direction" in english


@pytest.mark.parametrize("zh", [True, False])
def test_it_passes_the_check_we_apply_to_the_model(zh):
    """The same invariant the delivery receipt is held to: what the server appends must
    already satisfy the rule we enforce on the model's own prose."""
    line = appended(zh=zh) if zh else appended(zh=False, name="Formulation", gives="the dosage form")
    answer = ("已记下：012 + 015 + 009 作为下一轮 panel。" if zh else
              "Recorded 012 + 015 + 009 as the next panel.") + line
    assert asked_in_prose_instead_of_on_a_card(snapshot(answer), answer, set(), "task_1") is None


def test_the_source_and_this_file_have_not_drifted_apart():
    """This asserts on a copy of the sentence, so it has to be the same sentence."""
    import pathlib
    source = (pathlib.Path(__file__).resolve().parents[2] / "backend" / "studio" / "agent.py").read_text()
    assert '"。想先改方向就说一声。")' in source
    assert '". Say so if you would rather change direction first."' in source
    # The literal, not the comment above it, which quotes what it replaced on purpose.
    assert '"。要我直接往下做吗？想先改方向就说一声。")' not in source
    assert '". Shall I go ahead, or would you rather change direction first?"' not in source
