#!/usr/bin/env python3
"""Can this endpoint actually drive AMPilot? Ask it, rather than reading a ranking.

    python tools/probe_model_endpoint.py --base-url https://host/v1 --api-key sk-... \
        --models gpt-5.4-mini,gpt-5-mini

Written after a day spent discovering, by hand and twice over, that the two questions a
provider is chosen on are not the two that matter here.

WHAT THE RANKINGS CANNOT TELL YOU. Price per token is nearly irrelevant at this
project's volume: a month of real development is about $58 at the most expensive
official rate. What decides whether a turn completes is (a) whether the endpoint has
capacity for a capable model right now, and (b) whether that model can emit a valid call
against a real tool schema. Measured on the configured relay on 2026-10-17, three models
returned "Upstream model ... in group default is overloaded" within seconds of each
other while two others answered -- and both of those, asked to drive the real interface,
failed: gpt-4.1-mini produced seven refusals and no successful tool call, and
gemini-2.5-flash produced twenty-two refusals against seven successes before the turn
failed. A provider that is cheap, up, and cannot form `ask_researcher` is of no use.

So this probe sends the SHAPE the product sends: a nested schema with an enum, a
maxItems of 3 and a maxLength of 70 on a label -- the constraint a live run once spent
six refusals against. It reports, per model: reachable, tool-call fidelity out of N, and
latency. A model that scores below N/N here will spend the researcher's turn on schema
errors no matter what it costs.

TWO CAVEATS STATED UP FRONT.

Passing is NECESSARY AND NOT SUFFICIENT. gpt-4.1-mini scores 5/5 on this probe and still
cannot drive a real run: one tool in isolation is not thirty tools with guards and a
research plan, and in a live turn it produced seven refusals and no successful call. Use
this to RULE OUT, and drive a real turn before trusting anything it passes.

And ONE RUN IS ONE WINDOW. Measured the same afternoon, two hours apart, on the same
endpoint and the same key: gpt-5.6-luna went 0/5 -- not a single tool call, every
response finishing as plain prose -- and then 5/5, at a 45 s median. gemini-2.5-flash
went 5/5 and then 4/5. The repeats here are concurrent, so they sample one moment well
and the hour not at all. A verdict wants the probe run several times across a day, and a
single 0/5 is a reason to look again rather than a property of the model.

Nothing is written, nothing is trained, and the key is never printed.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# A tool shaped like `ask_researcher`: the limits a live run actually collided with.
TOOL = {"type": "function", "function": {
    "name": "ask_researcher",
    "description": "Ask ONE short consequential question with 2-3 alternatives and a recommendation.",
    "parameters": {"type": "object", "additionalProperties": False, "properties": {
        "question": {"type": "string", "maxLength": 220},
        "why_it_matters": {"type": "string", "maxLength": 400},
        "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "properties": {
                "label": {"type": "string", "minLength": 3, "maxLength": 70},
                "description": {"type": "string", "maxLength": 360}},
            "required": ["label", "description"]}},
        "recommendation": {"type": "string", "maxLength": 600}},
        "required": ["question", "why_it_matters", "options", "recommendation"]}}}

PROMPT = ("你是抗菌肽研究助手。研究者说：我要针对耐碳青霉烯鲍曼不动杆菌设计一批抗菌肽，"
          "用于导管涂层。你必须调用 ask_researcher 问我首轮生成的长度窗口，"
          "给三个选项和一个建议。全部用中文。")


def one_call(base_url: str, api_key: str, model: str, budget: int) -> tuple[str, float]:
    body = {"model": model, "messages": [{"role": "user", "content": PROMPT}],
            "tools": [TOOL], "tool_choice": "auto", "max_tokens": budget}
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"})
    started = time.time()
    try:
        answer = json.loads(urllib.request.urlopen(request, timeout=180).read())
    except urllib.error.HTTPError as error:
        try:
            said = json.loads(error.read()).get("error", {}).get("message", "")[:90]
        except Exception:
            said = ""
        return (f"HTTP {error.code}" + (f": {said}" if said else "")), time.time() - started
    except Exception as error:
        return type(error).__name__, time.time() - started

    elapsed = time.time() - started
    choice = (answer.get("choices") or [{}])[0]
    tool_calls = choice.get("message", {}).get("tool_calls") or []
    if not tool_calls:
        return f"no tool call (finish={choice.get('finish_reason')})", elapsed
    try:
        arguments = json.loads(tool_calls[0]["function"]["arguments"])
    except Exception:
        # Almost always truncation; the caller's budget is generous so that this is rare.
        return f"arguments are not JSON (finish={choice.get('finish_reason')})", elapsed
    options = arguments.get("options") or []
    if not 2 <= len(options) <= 3:
        return f"schema: {len(options)} options, the limit is 3", elapsed
    if any(len(option.get("label", "")) > 70 for option in options):
        return "schema: a label is over 70 characters", elapsed
    if not {"question", "why_it_matters", "options", "recommendation"} <= set(arguments):
        return "schema: a required field is missing", elapsed
    return "OK", elapsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--models", required=True, help="comma-separated")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--budget", type=int, default=16384,
                        help="max_tokens; generous on purpose, so a failure is the model "
                             "and not truncation")
    arguments = parser.parse_args()
    models = [m.strip() for m in arguments.models.split(",") if m.strip()]

    print(f"endpoint {arguments.base_url}   {arguments.repeats} calls per model, "
          f"max_tokens {arguments.budget:,}\n")
    print(f"{'model':<22}{'usable':>8}{'median':>9}  outcomes")
    verdicts = {}
    with ThreadPoolExecutor(max_workers=min(8, len(models))) as pool:
        futures = {m: [pool.submit(one_call, arguments.base_url, arguments.api_key, m,
                                   arguments.budget) for _ in range(arguments.repeats)]
                   for m in models}
        for model in models:
            results = [f.result() for f in futures[model]]
            outcomes = [r[0] for r in results]
            good = sum(1 for o in outcomes if o == "OK")
            timings = [t for o, t in results if o == "OK"]
            median = f"{statistics.median(timings):.1f}s" if timings else "--"
            shown = ", ".join(sorted(set(o for o in outcomes if o != "OK")))[:70]
            print(f"{model:<22}{good}/{arguments.repeats:<6}{median:>9}  {shown}")
            verdicts[model] = good == arguments.repeats

    usable = [m for m, ok in verdicts.items() if ok]
    print()
    if usable:
        print(f"  Usable on this probe: {', '.join(usable)}")
        print("  Necessary, NOT sufficient: one tool in isolation is not thirty tools with")
        print("  guards. gpt-4.1-mini scores 5/5 here and cannot drive a real run. Put a")
        print("  real turn through the interface before trusting any of these.")
    else:
        print("  Nothing here can form a valid tool call. This endpoint cannot run AMPilot,")
        print("  at any price.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
