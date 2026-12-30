"""A small context for unmistakable introductions in an otherwise empty thread.

This is an exact whole-message allowlist, not a classifier for scientific intent.
Anything with research context, an attachment, or another request retains the
normal research prompt and all its review rules.
"""
import re


_INTRODUCTIONS = {
    "hello", "hi", "hey", "hello ampilot", "hi ampilot",
    "what can you do", "what can ampilot do", "what is ampilot",
    "hello what can you do", "hi what can you do", "hey what can you do",
    "introduce yourself", "tell me about ampilot",
    "你好", "您好", "嗨", "你好ampilot", "您好ampilot",
    "你能做什么", "你可以做什么", "你有什么功能", "你是谁",
    "你好你能做什么", "您好你能做什么", "你好你可以做什么", "您好你可以做什么",
    "介绍一下你自己", "介绍一下ampilot", "ampilot是什么",
}

# Unlike the user's exact introduction allowlist, an optional invitation in the
# reply is not tied to one sentence or line layout. Recognize its open subject
# and conversational purpose, while leaving actual choices to the card guard.
_OPEN_ENGLISH_SUBJECT = re.compile(
    r"\b(?:what|where|how)\s+(?:(?:would|do|can|could|should|may|are|is)\s+)?"
    r"(?:you|your|we|i)\b"
    r"|\b(?:what|which)\s+(?:(?:research|current|specific|particular)\s+)?"
    r"(?:topic|task|problem|question|project|area|aspect|goal)\b", re.IGNORECASE)
_OPEN_ENGLISH_PURPOSE = re.compile(
    r"\b(?:help|work|working|explore|discuss|learn|start|begin|focus|tackle|understand)\b",
    re.IGNORECASE)
_OPEN_ENGLISH_GENERIC_DO = re.compile(
    r"^what (?:(?:would|do) you (?:like|want|hope) to do|can (?:i|we) do(?: for you)?)"
    r"(?: (?:first|next|today|now|together))*$", re.IGNORECASE)
_OPEN_CHINESE_SUBJECT = re.compile(r"(?:你|您|我们|咱们|我).*(?:想|希望|需要|可以|能|正在|现在|目前|手头)")
_OPEN_CHINESE_PURPOSE = re.compile(r"帮|讨论|聊|了解|探索|开始|着手|研究|解决|推进|做|处理|关注")
_OPEN_CHINESE_OBJECT = re.compile(
    r"什么(?:[呢呀吗]?$|[^，。！？\n]{0,6}(?:问题|话题|任务|项目|研究|方向))"
    r"|哪里|哪(?:个|一)?(?:研究)?(?:问题|话题|任务|项目|方向|部分|方面|块)"
    r"|有什么可以帮")

INTRODUCTION_CONTRACT = """You are AMPilot, a collaborative antimicrobial-peptide research assistant.
The user is greeting you or asking what AMPilot does, in a fresh conversation.
Answer directly in the language of their message. A greeting can be one or two sentences;
a capability introduction can have a short opening and up to five short, clear bullets.

AMPilot helps researchers explain concepts, find and organize literature and knowledge-base
evidence, propose and computationally compare peptide candidates when requested, discuss
formulation and production choices, and prepare traceable research handoffs and reports.
Supported sequence records can be viewed as interactive maps. Describe these as capabilities,
not work already performed. Computational predictions and proposed designs are not experimental
validation, demonstrated safety, or a universally executable laboratory protocol. Researchers
contribute their goals, constraints and experience and make consequential decisions.

No design or action is requested here. Do not invent results, citations, available model names,
experimental guarantees or completed work. Do not start an intake questionnaire, make a plan,
generate candidates, or claim to have searched, tested, saved or built anything. No tool is needed
for this introduction. If inviting the user to describe their task, prefer a short optional
statement such as "Feel free to describe what you are working on", in their language. Do not
require an answer or present a decision card. Keep implementation details out of the reply.
"""


def introduction_messages(snapshot):
    """Return compact messages only when no user request or saved context is omitted."""
    users = [m for m in snapshot.get("messages", []) if m.get("role") == "user"]
    if len(users) != 1:
        return None
    user = users[0]
    if user.get("attachment_ids") or user.get("is_option_response") or user.get("question_id"):
        return None
    if (snapshot.get("project") or {}).get("notes"):
        return None
    if any(snapshot.get(key) for key in (
        "plan", "questions", "research_items", "artifacts", "attachments", "sources",
        "decisions", "measurements", "researcher_notes", "proposals", "deliveries",
        "recoverable_report_draft", "analysis_previews",
    )):
        return None
    # A retry can contain an empty assistant placeholder; substantive prior prose
    # stays on the normal path so no failed answer or earlier instruction is lost.
    if any(m.get("role") != "user" and str(m.get("text") or "").strip()
           for m in snapshot.get("messages", [])):
        return None
    text = str(user.get("text") or "").strip()
    normalized = re.sub(r"[\s,，.!?。！？]+", " ", text.casefold()).strip()
    # Chinese punctuation does not separate words; English spaces still matter.
    if re.search(r"[\u3400-\u9fff]", normalized):
        normalized = normalized.replace(" ", "")
    if normalized not in _INTRODUCTIONS:
        return None
    return [{"role": "system", "content": INTRODUCTION_CONTRACT},
            {"role": "user", "content": text}]


def is_open_introduction_invitation(snapshot, answer, tools_used):
    """An invitation to start talking carries no scientific decision to record."""
    if tools_used or introduction_messages(snapshot) is None:
        return False
    # Markdown emphasis and a same-paragraph capability introduction must not
    # turn a conversational invitation into a second model call.
    text = re.sub(r"[*_`]", "", str(answer or "")).strip()
    # Never let a friendly last line conceal an earlier consequential question.
    if len(re.findall(r"[?？]", text)) != 1:
        return False
    before_question = re.split(r"[?？]", text, maxsplit=1)[0]
    question = re.split(r"[.!。！;；\n]", before_question)[-1].strip(" #>\"“”")
    # Look at the question, not capability bullets that legitimately explain
    # comparing production choices or helping the researcher make a selection.
    if re.search(r"\b(?:choose|pick|select|confirm|approve|agree|or|versus|vs)\b"
                 r"|选择|选定|确认|同意|批准|还是|或者|或是|二选|选项", question, re.IGNORECASE):
        return False
    if re.search(r"\b(?:answer|use|complete|fill out|choose from|confirm using)\b[^.!?\n]*"
                 r"\b(?:card|options)\b|(?:请|使用|填写|回答|完成)[^。！？\n]*(?:卡片|选择卡|确认卡|选项)",
                 text, re.IGNORECASE):
        return False
    if re.search(r"(?:^|[.!?。！？\n])\s*(?:please\s+)?(?:choose|pick|select|confirm|approve)\b"
                 r"|\b(?:can|could) you (?:confirm|approve|choose|pick|select)\b"
                 r"|请(?:你|您)?(?:确认|同意|批准|选择|选定)", text, re.IGNORECASE):
        return False
    return bool(
        (_OPEN_ENGLISH_SUBJECT.search(question) and _OPEN_ENGLISH_PURPOSE.search(question))
        # Auxiliary "do" alone also occurs in scientific intake questions
        # ("What do you want the maximum charge to be?"). Accept it only in
        # a generic invitation with no scientific object or requested value.
        or _OPEN_ENGLISH_GENERIC_DO.fullmatch(question)
        or re.search(r"\bwhat brings you\b", question, re.IGNORECASE)
        or (_OPEN_CHINESE_SUBJECT.search(question) and _OPEN_CHINESE_PURPOSE.search(question)
            and _OPEN_CHINESE_OBJECT.search(question))
        or re.search(r"有什么可以帮(?:你|您)(?:的)?(?:吗)?$", question)
    )
