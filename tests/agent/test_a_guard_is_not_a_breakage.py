"""A failed tool call says whether it was our guard or the step breaking.

A researcher reading the trace saw "step did not succeed" for both. Over this deployment's
own events: 533 failures, of which 235 were followed by the same tool completing and a
further ~85 were a guard telling the agent to do something else first, which it then did.
Four were a tool actually breaking. So most of what read as breakage was the agent being
steered, spread over 130 distinct messages -- which is why the interface cannot be left to
guess from the text.

The distinction already existed where the exception is caught; it just never reached the
event.
"""
from runtime.studio_store import Conflict
from studio.agent import _error_is_guidance, _safe_error


def test_our_own_guards_are_guidance():
    for exc in (ValueError("Say which one you would start from."),
                KeyError("candidate_id"),
                RuntimeError("Refresh update_research_plan first."),
                Conflict("saved under you")):
        assert _error_is_guidance(exc) is True, exc


def test_a_broken_step_is_not():
    import httpx
    for exc in (httpx.TimeoutException("slow"), OSError("disk"), TypeError("bad call")):
        assert _error_is_guidance(exc) is False, exc


def test_guidance_keeps_its_instruction_and_a_fault_does_not_leak_detail():
    """The two halves of the same decision: the text is why the flag is worth carrying."""
    told = "This question offers alternatives but recommends none of them."
    assert _safe_error(ValueError(told)) == told
    assert "Retry" in _safe_error(OSError("ENOSPC on /dev/disk3s1"))
    assert "disk3s1" not in _safe_error(OSError("ENOSPC on /dev/disk3s1"))
