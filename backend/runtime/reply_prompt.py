"""Expose a direct question in the latest published reply as optional navigation.

No choice, authorization or question record is inferred from a sentence.
"""
from __future__ import annotations

import hashlib
import json
import re

from runtime.discussion_options import discussion_options

_DIRECT = re.compile(
    r"(?:(?:do|did|would|will|have|can|could|are|should) you\b|"
    r"(?:is|are) (?:your|there)\b|(?:should|shall|can|could) (?:I|we)\b|"
    r"(?:which|what|where|when|how)\b[^?？]{0,90}\b(?:you|your|should we|should I)\b|"
    r"(?:请问[，, ]*)?(?:你|您|是否需要我|需要我|要不要我|希望我|想让我))",
    re.IGNORECASE,
)
_FOOTER = re.compile(r"^\*\*(?:Next\*\* is |接下来\*\*是)")
_BOUNDARY = re.compile(r"(?<=[。！？])|(?<=[.!?])\s+")
_WAITING = re.compile(r"(?:\b(?:wait(?:ing)? for your (?:answer|reply|response|input)|"
                      r"until you (?:reply|respond|decide))\b|等[你您](?:的)?(?:答复|回复|回答|确认))", re.I)
# Recognize the exact editable discussion starters already sent by older clients.
# A discussion is not a recorded choice, even if the topic names a stage.
_DISCUSSION = re.compile(
    r"(?:^|\n\n)(?:Let[’']s discuss [“\"](?P<en>[^”\"\n]{1,160})[”\"]\. What is still undecided\? "
    r"Explain the options and trade-offs, and wait for my reply before making changes\."
    r"|我想先讨论“(?P<zh>[^”\n]{1,160})”。还有什么需要我确认？请解释各个选项和取舍，等我回复后再做更改。"
    r"|Summarize what is saved and what still needs my input\. Ask one question at a time, "
    r"explain the options and trade-offs, and wait for my reply before making changes\."
    r"|请先梳理哪些内容已保存、哪些还需要我确认。请一次问一个问题，列出可选项和各自的取舍，等我回复后再做更改。)$"
)


def _closing_lines(text):
    lines = []
    fence = None
    for line in text.splitlines():
        value = line.strip()
        if fence:
            if value.startswith(fence):
                fence = None
        elif value.startswith(("```", "~~~")):
            fence = value[:3]
        elif (value and not _FOOTER.match(value) and "|" not in value
              and not value.startswith((">", "#", "`", '"', "“", "「"))
              and not re.match(r"^(?:[-*+]|[0-9]+[.)])\s+", value)):
            # Lists and tables must not displace their question from the closing prose.
            lines.append(value)
    return lines[-3:]


def direct_question(text: str) -> str:
    """Allow a short explanation after the question, including on the same line."""
    for line in reversed(_closing_lines(text)):
        for sentence in reversed(_BOUNDARY.split(line[-900:].replace("**", ""))):
            question = sentence.strip()
            if (len(question) <= 350 and question.endswith(("?", "？")) and _DIRECT.match(question)
                    and not any(token in question for token in ("://", "](", "`"))):
                return question
    return ""


def reply_context(text, messages):
    """A request to explain choices should lead to a reply, not the same request."""
    if not text.strip():
        return None
    user = next((m for m in reversed(messages) if m.get("role") == "user"), {})
    discussion = _DISCUSSION.search((user.get("text") or "").strip())
    question = direct_question(text)
    if question or discussion or any(_WAITING.search(line) for line in _closing_lines(text)):
        return {"question": question, "topic": (discussion["en"] or discussion["zh"] or "") if discussion else ""}
    return None


_OPTION_TOO_LONG = re.compile(
    r"^Invalid tool arguments at options/([0-9]{1,4})/description: maxLength=([0-9]{1,8}), got ([0-9]{1,8})\."
)


def presentation_issue(error):
    """Normalize only fixed validation fields. Never display raw tool arguments."""
    if match := _OPTION_TOO_LONG.match(str(error)):
        index, limit, size = map(int, match.groups())
        return {"code": "option_too_long", "option": index + 1, "limit": limit, "size": size}
    if str(error).startswith("Intake has already asked two clarifications"):
        return {"code": "clarification_limit"}
    return {"code": "card_unavailable"}


def published_card_issues(db, thread_id, task_id, text):
    """Project a failed delivery only onto the reply that actually published it."""
    if not text or not ("Open questions remain." in text or "以下问题仍未决定。" in text):
        return []
    bullets = [line[2:] for line in text.splitlines() if line.startswith("- ")]
    issues = []
    for row in db.execute("""SELECT data FROM events WHERE thread_id=? AND task_id=?
                             AND kind='delivery.question_not_presented' ORDER BY seq""",
                          (thread_id, task_id)):
        data = json.loads(row["data"])
        question = " ".join(str(data.get("question") or "").split())
        if question and any(line == question or line.startswith((question + " (", question + "（"))
                            for line in bullets):
            issues.append({"question": question, **presentation_issue(data.get("error"))})
    return issues


def reply_prompt(snapshot):
    """Read-only hint for old and new conversations, scoped to the same task."""
    tasks = snapshot.get("tasks") or []
    messages = snapshot.get("messages") or []
    if not tasks or not messages or tasks[-1]["status"] != "completed":
        return None
    task, message = tasks[-1], messages[-1]
    if (message["role"] != "assistant" or message.get("status") != "completed"
            or message.get("task_id") != task["id"]):
        return None
    if any(row.get("status") == "pending" or row.get("task_id") == task["id"]
           for key in ("questions", "proposals") for row in snapshot.get(key, [])):
        return None
    text = message.get("text") or ""
    if issues := snapshot.get("card_delivery_issues"):
        # These are diagnostics. Never present rejected options or turn an
        # ordinary chat message into an answer to one or more unavailable cards.
        return {"task_id": task["id"], "message_id": message["id"], "delivery_issues": issues}
    context = reply_context(text, messages)
    options = discussion_options(text)
    if not context and not options:
        return None
    prompt = {"task_id": task["id"], "message_id": message["id"],
              **(context or {"topic": "", "question": ""})}
    if options:
        prompt["options"] = options
    # A repeated table can appear immediately after a reply with no topic
    # heading. Only carry that heading across the direct response to the card.
    user = next((m for m in reversed(messages) if m.get("role") == "user"), {})
    signature = option_key(prompt)
    for previous in reversed(snapshot.get("discussion_replies", [])):
        if not same_question(prompt, signature, previous, user.get("id")):
            continue
        prompt["previous"] = previous
        prompt["topic"] = prompt["topic"] or previous["topic"]
        break
    # An earlier native clarification may be repeated verbatim in prose.
    # This only affects the display. A pending card always has priority.
    if prompt["question"] and "previous" not in prompt:
        for q in reversed(snapshot.get("questions", [])):
            payload = q.get("payload") or {}
            if (q.get("status") != "answered" or not q.get("response")
                    or payload.get("question_kind") != "clarification"
                    or payload.get("design_brief") or payload.get("execution_step")
                    or q.get("title") != prompt["question"]):
                continue
            if option_key(payload) == signature:
                prompt["previous"] = {"response": q["response"], "choice": ""}
                break
    return prompt


def option_key(prompt):
    """Compare the whole set, including qualifications, independently of row order."""
    pairs = sorted((str(item.get("label") or ""), str(item.get("description") or ""))
                   for item in prompt.get("options") or [] if isinstance(item, dict))
    return hashlib.sha256(json.dumps(pairs, ensure_ascii=False).encode()).hexdigest() if pairs else ""


def same_question(prompt, signature, previous, last_user_id):
    if previous["option_key"] != signature:
        return False
    question = " ".join(prompt["question"].split())
    if question != " ".join(previous["question"].split()):
        return False
    if prompt["topic"] != previous["topic"]:
        if prompt["topic"] or previous["response_message_id"] != last_user_id:
            return False
    if question:
        return True
    if not prompt.get("options"):
        return False
    if prompt["topic"]:
        return prompt["topic"] == previous["topic"]
    return previous["response_message_id"] == last_user_id


def discussion_history(db, thread_id, messages):
    # The original text stays in messages. The event only links the two sides.
    by_id = {m["id"]: m for m in messages}
    history = []
    for row in db.execute("""SELECT data FROM events WHERE thread_id=?
                             AND kind='discussion.answered' ORDER BY seq""", (thread_id,)):
        link = json.loads(row["data"])
        response = by_id.get(link["response_message_id"])
        source = by_id.get(link["message_id"])
        if source and source["role"] == "assistant" and response and response["role"] == "user":
            history.append({**link, "response": response["text"]})
    return history


def latest_prompt(db, thread_id):
    """Recheck ownership under the submit lock, without a second connection."""
    task = db.execute("""SELECT id,status FROM tasks WHERE thread_id=?
                         ORDER BY created DESC,rowid DESC LIMIT 1""", (thread_id,)).fetchone()
    if not task:
        return None
    if any(db.execute(f"""SELECT 1 FROM {table} WHERE thread_id=?
                         AND (status='pending' OR task_id=?) LIMIT 1""",
                      (thread_id, task["id"])).fetchone() for table in ("questions", "proposals")):
        return None
    last = db.execute("""SELECT id,task_id,role,status,text FROM messages
                         WHERE thread_id=? ORDER BY seq DESC LIMIT 1""", (thread_id,)).fetchone()
    if not last or last["role"] != "assistant" or published_card_issues(
            db, thread_id, task["id"], last["text"]):
        return None
    user = db.execute("""SELECT id,role,text FROM messages WHERE thread_id=? AND role='user'
                         ORDER BY seq DESC LIMIT 1""", (thread_id,)).fetchone()
    messages = ([dict(user)] if user else []) + [dict(last)]
    # Keep the original topic when editing an immediately repeated table.
    prior = db.execute("""SELECT data FROM events WHERE thread_id=?
                          AND kind='discussion.answered' ORDER BY seq DESC LIMIT 1""",
                       (thread_id,)).fetchone()
    return reply_prompt({"tasks": [dict(task)], "messages": messages,
                         "discussion_replies": [json.loads(prior["data"])] if prior else []})


def navigation_footer(text: str) -> str:
    """Return only the exact suffix used by the old navigation template."""
    before, separator, tail = text.rstrip().rpartition("\n\n")
    if separator and "\n" not in tail and (
        (tail.startswith("**Next** is ") and tail.endswith(". Say so if you would rather change direction first."))
        or (tail.startswith("**接下来**是「") and tail.endswith("。想先改方向就说一声。"))
    ):
        return text[len(before):]
    return ""


def discussion_memory(replies):
    """Recent chat answers for continuity, separate from any formal approvals."""
    recent, seen = [], set()
    for row in reversed(replies):
        key = (row["topic"], row["question"], row["option_key"])
        if key in seen:
            continue
        seen.add(key)
        answer = row["response"]
        item = {k: row[k] for k in ("topic", "question", "choice", "response_message_id")}
        # Don't truncate a qualification and present a partial answer as final.
        if len(answer) <= 600:
            item["response"] = answer
        else:
            item.pop("choice")
            item["read_full_reply_before_using"] = True
        recent.append(item)
        if len(recent) == 8:
            break
    return recent[::-1]
