"""Synthetic transit timetable. No external records or model calls."""
import copy
import json

import pytest

from studio.compact_json import compact_tool_messages


def tool(value, call_id="t"):
    return {"role": "tool", "tool_call_id": call_id,
            "content": json.dumps(value, ensure_ascii=False)}


def expanded(message, *, array=False):
    result = json.loads(message["content"])
    assert "$tool_value" in result.pop("$tool_values_note")
    pool = result.pop("$tool_values")

    def restore(value):
        if isinstance(value, list):
            return [restore(item) for item in value]
        if isinstance(value, dict):
            if "$tool_value" in value:
                assert set(value) == {"$tool_value"}
                return restore(pool[value["$tool_value"]])
            return {key: restore(item) for key, item in value.items()}
        return value

    return restore(result["result"] if array else result)


def timetable():
    source = {"source": "Timetable A", "version": "v4.2", "region": "北区",
              "limitations": ["Only weekdays, no bank holidays. " * 8,
                              "Timings are estimates, not observations. " * 8]}
    return {"page": 2, "rows": [
        {"id": f"bus-{i}", "delay": (i - 40) / 3, "samples": i + 4,
         "estimate": {"method": {**source, "version": f"v4.{i % 3}"},
                      "uncertainty": [i / 5, i / 2]}}
        for i in range(170)]}


def test_large_table_retains_every_value_type_source_and_position():
    table = timetable()
    messages = [tool(table)]
    original = copy.deepcopy(messages)
    compact, stats = compact_tool_messages(messages)
    raw, encoded = messages[0]["content"], compact[0]["content"]
    assert 120000 < len(raw.encode()) < 155000
    assert len(encoded) < len(raw) / 4
    assert stats["saved_characters"] == len(raw) - len(encoded)
    assert stats["json_references"] >= 170 and stats["deduplicated_tool_messages"] == 1
    assert json.dumps(expanded(compact[0])) == json.dumps(table)
    for i, row in enumerate(json.loads(encoded)["rows"]):
        assert row["estimate"]["method"]["version"] == f"v4.{i % 3}"
        assert row["estimate"]["method"]["source"] == "Timetable A"
    assert messages == original
    assert compact_tool_messages(messages) == (compact, stats)
    assert compact_tool_messages(compact)[0] == compact


def test_nested_duplicates_and_pages_are_self_contained():
    passage = "列车: A/B~C " * 80
    values = [{"01/层": [passage, passage], "mark": n} for n in (True, 1, 1.0, 0.0, -0.0)] * 3
    messages = [tool(values, "a"), tool(values, "b")]
    compact, stats = compact_tool_messages(messages)
    assert stats["deduplicated_tool_messages"] == 2
    assert [m["tool_call_id"] for m in compact] == ["a", "b"]
    for message in compact:
        assert json.dumps(expanded(message, array=True)) == json.dumps(values)


@pytest.mark.parametrize("raw", [
    "plain text " * 500, None, ["unsupported"],
    '{"bad":' + " " * 3000, '{"outer":' + "[" * 1100 + "]" * 1100 + "}",
    '{"data": ["' + "a" * 2500 + '", "' + "b" * 2500 + '"]}',
    '{"items":["' + "c" * 192 + '","' + "c" * 192 + '"],"pad":"' + "x" * 2000 + '"}',
])
def test_no_unprofitable_or_opaque_rewrite(raw):
    messages = [{"role": "tool", "content": raw}]
    compact, stats = compact_tool_messages(messages)
    assert compact == messages and not any(stats.values())


@pytest.mark.parametrize("prefix", ['"$tool_value":0', '"$tool_values":[]', '"$tool_values_note":true',
                                    '"x":1,"x":2', '"x":0.123456789012345678901', '"x":-0', '"x":NaN'])
def test_ambiguous_or_non_roundtripping_json_is_left_alone(prefix):
    raw = '{"nested":{' + prefix + '},"rows":' + json.dumps(["x" * 700] * 5) + '}'
    messages = [{"role": "tool", "content": raw}]
    assert compact_tool_messages(messages)[0] == messages


def test_never_processes_requests_or_other_roles():
    messages = [{**tool(timetable()), "role": role} for role in ("system", "assistant", "user")]
    messages[1]["tool_calls"] = [{"id": "t", "function": {"arguments": messages[0]["content"]}}]
    before = copy.deepcopy(messages)
    compact, stats = compact_tool_messages(messages)
    assert compact == before and not any(stats.values())
