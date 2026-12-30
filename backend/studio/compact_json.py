"""Lossless, request-only interning of repeated JSON in large tool results."""
import json

_MIN_MESSAGE = 2048
_MIN_VALUE = 192
_REF = "$tool_value"
_POOL = "$tool_values"
_NOTE = "$tool_values_note"
_LEGEND = ('Replace each {"$tool_value":"R1"} with the exact content of $tool_values.R1, '
           'and likewise for other keys. References apply only within this JSON object.')
_PROVENANCE = {"source", "version", "model_version", "model_name", "source_id", "id"}


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs) or any(k in result for k in (_REF, _POOL, _NOTE)):
        raise ValueError("Duplicate or reserved key")
    return result


def _number(text):
    # External JSON may have higher precision than a Python float. If Python
    # cannot round-trip the spelling, leave the whole tool response untouched.
    value = float(text) if any(c in text for c in ".eE") else int(text)
    if str(value) != text:
        raise ValueError("Non-round-tripping number")
    return value


def _compact(raw):
    root = json.loads(raw, object_pairs_hook=_object, parse_float=_number, parse_int=_number)
    if not isinstance(root, (dict, list)):
        return raw, 0
    first = {}
    shared = {}
    references = 0

    def visit(parent, key, depth):
        nonlocal references
        item = parent[key]
        if depth > 32 or not isinstance(item, (dict, list, str)):
            return
        # Compare actual encodings, not hashes or Python equality (1 == True).
        # Record the first location, then move the value into the legend only
        # on a repeat. Identical subtrees need no further walk.
        if isinstance(item, str) and len(item) < _MIN_VALUE:
            return
        encoded = _encode(item)
        if len(encoded) < _MIN_VALUE:
            return
        # Keep short identity fields beside their row whenever the large
        # children can be shared separately. Positional lookups are brittle
        # when several method versions differ in a single field.
        if isinstance(item, dict) and _PROVENANCE.intersection(item) and any(
                isinstance(v, (dict, list, str)) and len(_encode(v)) >= _MIN_VALUE
                for v in item.values()):
            for child in item:
                visit(item, child, depth + 1)
            return
        if encoded in first:
            container, location = first[encoded]
            value = container[location]
            if not isinstance(value, dict) or _REF not in value:
                label = f"R{len(shared) + 1}"
                container[location] = {_REF: label}
                shared[label] = value
                references += 1
            parent[key] = container[location]
            references += 1
            return
        first[encoded] = (parent, key)
        if isinstance(item, (dict, list)):
            for child in item if isinstance(item, dict) else range(len(item)):
                visit(item, child, depth + 1)

    for key in root if isinstance(root, dict) else range(len(root)):
        visit(root, key, 1)
    if not shared:
        return raw, 0
    result = {_NOTE: _LEGEND, _POOL: shared}
    if isinstance(root, list):
        result["result"] = root
    else:
        result.update(root)
    encoded = _encode(result)
    return (encoded, references) if len(encoded) < len(raw) else (raw, 0)


def compact_tool_messages(messages):
    """Keep each tool message self-contained even if other pages are later removed."""
    result = list(messages)
    stats = {"saved_characters": 0, "json_references": 0, "deduplicated_tool_messages": 0}
    for i, message in enumerate(result):
        raw = message.get("content")
        if message.get("role") != "tool" or not isinstance(raw, str) or len(raw) < _MIN_MESSAGE:
            continue
        try:
            compact, count = _compact(raw)
        except (ValueError, RecursionError, OverflowError):
            # Opaque text, malformed JSON and unsupported encodings stay intact.
            continue
        if count:
            result[i] = {**message, "content": compact}
            stats["saved_characters"] += len(raw) - len(compact)
            stats["json_references"] += count
            stats["deduplicated_tool_messages"] += 1
    return result, stats


def compact_json(raw):
    """Share exact repeats in a serialized snapshot without changing stored data."""
    if len(raw) < 32000:
        return raw
    try:
        return _compact(raw)[0]
    except (ValueError, RecursionError, OverflowError):
        return raw
