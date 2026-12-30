"""Explicit researcher limits override inferred batch approvals and plan text."""
import re


def answered_design_brief(question):
    """An intake answer does not adopt a proposed batch attached to its card.

    A clarification may carry a provisional brief for context. Choosing a food
    category on that card is still only a fact about the application, not approval
    to generate candidates or replace an earlier approved scope. Historically the
    same default clarification kind was persisted for real approvals too. Unmarked
    old cards retain their prior semantics; their intent cannot be reconstructed
    from the kind alone without discarding existing scope and parameter guards.
    """
    payload = question.get("payload") or {}
    role = payload.get("design_brief_role")
    return (question.get("status") == "answered"
            and isinstance(payload.get("design_brief"), dict)
            and (role is None or (role == "approval"
                                  and payload.get("question_kind") in {"decision", "execution"})))


def reference_map_only(snapshot):
    """Read the researcher's latest explicit map direction, never model prose.

    An answered alternative can narrow a shared design brief. A later explicit
    insert/construct request reopens that branch without discarding history.
    """
    for message in reversed(snapshot.get("messages") or []):
        if message.get("role") != "user":
            continue
        text = str(message.get("text") or "")
        if re.search(r"(?:not|don't|do not).{0,30}reference[- ]only|不要.*仅.*参考", text, re.I):
            return False
        if re.search(r"(?:keep|use|make|leave|want).{0,30}(?:map|backbone).{0,25}reference[- ]only|(?:keep|use|want).{0,25}reference[- ]only.{0,25}(?:map|backbone)|仅.*参考.*(?:图|骨架)", text, re.I):
            return True
        if re.search(r"(?:design|build|produce|create).{0,45}(?:insert|construct)|(?:构建|设计).{0,20}(?:插入|质粒)", text, re.I):
            return False
    return False

_NO_GENERATION = re.compile(
    r"\b(?:do not|don't|don’t|never)\b[^.!?\n]{0,100}\b(?:generate|generating|sample|sampling)\b"
    r"|\bno\s+(?:new\s+)?(?:(?:candidate|peptide|sequence)\s+)?generation\b"
    r"|(?:不要|不需要|先不|暂不|别)[^。！？\n]{0,25}(?:生成|采样)", re.I)
_GENERATION_REQUEST = re.compile(
    r"\b(?:generate|sample|run)\b[^.!?\n]{0,60}\b(?:batch|candidates?|peptides?|sequences?)\b"
    r"|(?:开始|现在|可以|请)[^。！？\n]{0,15}(?:生成|采样)", re.I)


def generation_declined(snapshot):
    """A short option click cannot erase a restriction; an explicit new request can."""
    for message in reversed(snapshot.get("messages") or []):
        if message.get("role") != "user" or message.get("is_option_response"):
            continue
        text = str(message.get("language_text", message.get("text") or ""))
        if _NO_GENERATION.search(text):
            return True
        if _GENERATION_REQUEST.search(text):
            return False
    return False
