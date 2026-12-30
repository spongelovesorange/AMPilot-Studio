"""Strict Chat Completions stream assembly for answers and private reviews."""
from __future__ import annotations

import json


class StreamFailure(ValueError):
    """Safe to surface without copying an upstream event, draft or tool arguments."""

    def __init__(self, outcome="invalid_stream", *, usage=None):
        self.outcome = outcome
        self.usage = usage
        description = ("ended unexpectedly" if outcome == "incomplete_stream"
                       else "returned an invalid or unsupported response")
        super().__init__(f"The model stream {description}. The incomplete response and all its tool calls "
                         "were discarded. Saved work remains available. Retry this question to continue.")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Ambiguous JSON")
        result[key] = value
    return result


def _nonfinite(_):
    raise ValueError("Non-finite JSON number")


def _object(raw):
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_nonfinite)
    except (ValueError, TypeError, RecursionError):
        raise StreamFailure() from None
    if not isinstance(value, dict):
        raise StreamFailure()
    return value


class ChatStream:
    """Assemble one choice. A transport EOF alone never commits a response."""

    def __init__(self):
        self.content = ""
        self.calls = {}
        self.usage = self.returned_model = self.finish_reason = None
        self.done = False
        self.generating = False

    def feed(self, raw):
        if raw == "[DONE]":
            self.done = True
            return
        event = _object(raw)
        if isinstance(event.get("usage"), dict):
            self.usage = event["usage"]
        if isinstance(event.get("model"), str):
            self.returned_model = event["model"][:120]
        if event.get("error"):
            raise StreamFailure("incomplete_stream")
        choices = event.get("choices", [])
        if not isinstance(choices, list) or len(choices) > 1:
            raise StreamFailure()
        if not choices:
            return  # The final usage frame usually carries no choices.
        choice = choices[0]
        if not isinstance(choice, dict) or choice.get("index", 0) != 0:
            raise StreamFailure()
        delta = choice.get("delta")
        if delta is None:
            delta = {}
        if not isinstance(delta, dict) or delta.get("function_call"):
            raise StreamFailure()
        # Keep only a boolean, never the provider's reasoning text. A model
        # already generating tokens must not incur a speculative second call.
        if any(delta.get(k) for k in ("reasoning", "reasoning_content", "thinking")):
            self.generating = True
        text = delta.get("content")
        parts = delta.get("tool_calls")
        if (text is not None and not isinstance(text, str)) or (parts is not None and not isinstance(parts, list)):
            raise StreamFailure()
        finish = choice.get("finish_reason")
        if self.finish_reason and (text or parts or (finish and finish != self.finish_reason)):
            raise StreamFailure()
        if finish is not None:
            if not isinstance(finish, str) or finish not in ("stop", "length", "tool_calls"):
                raise StreamFailure()
            self.finish_reason = finish
        if text:
            self.content += text
        for part in parts or []:
            self._append_call(part)

    def _append_call(self, part):
        if not isinstance(part, dict) or part.get("type") not in (None, "function"):
            raise StreamFailure()
        index = part.get("index", 0)
        if type(index) is not int or index < 0:
            raise StreamFailure()
        entry = self.calls.setdefault(index, {"id": "", "type": "function",
                                              "function": {"name": "", "arguments": ""}})
        ident = part.get("id")
        if ident is not None and not isinstance(ident, str):
            raise StreamFailure()
        if ident:
            if entry["id"] and entry["id"] != ident:
                raise StreamFailure()
            entry["id"] = ident
        fn = part.get("function")
        if fn is None:
            return
        if not isinstance(fn, dict):
            raise StreamFailure()
        for key in ("name", "arguments"):
            fragment = fn.get(key)
            if fragment is not None:
                if not isinstance(fragment, str):
                    raise StreamFailure()
                entry["function"][key] += fragment

    def validate(self, *, allow_tools=True):
        if self.finish_reason == "length":
            return  # The caller records usage and applies its output budget policy.
        if self.finish_reason is None and (not self.done or self.calls or self.content):
            raise StreamFailure("incomplete_stream")
        if self.finish_reason == "tool_calls" and not self.calls:
            raise StreamFailure()
        if self.calls and not allow_tools:
            raise StreamFailure()
        # Validate the whole batch before even the first side effect. A broken
        # later call must never leave a half-executed group to replay on Retry.
        seen = set()
        for index in range(len(self.calls)):
            call = self.calls.get(index)
            if not call or not call["id"].strip() or call["id"] in seen or not call["function"]["name"].strip():
                raise StreamFailure()
            seen.add(call["id"])
            _object(call["function"]["arguments"])
