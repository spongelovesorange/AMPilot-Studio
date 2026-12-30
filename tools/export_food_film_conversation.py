"""Publish only the deliberately created food-film demo, never a guest database.

Inputs are an explicit snapshot and its signed local checkpoint. Output is an
allowlisted, read-only conversation, without runtime context or model requests.
"""
import argparse
import csv
import io
import json
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path

DEMO_THREAD = "thread_34d5afa653154a828070"
TITLES = ["The starting question", "Choose the spoilage target", "Confirm the design brief",
          "Generate and evaluate", "Compare a small panel", "Choose the film strategy",
          "Define the food and material", "Chemical synthesis", "Recombinant production",
          "Review the assembled design", "Save the final report", "Final verification"]
BASE = "/public/examples/cheese-film/"


def export(snapshot, checkpoint, output):
    s = json.loads(Path(snapshot).read_text())
    assert s["thread"]["id"] == DEMO_THREAD, "Only the purpose-created demonstration may be published"
    assert s["tasks"][-1]["status"] == "completed", "Wait for the final real agent reply"
    with zipfile.ZipFile(io.BytesIO(Path(checkpoint).read_bytes()[32:])) as archive:
        database = archive.read("studio.sqlite")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "demo.sqlite"
        path.write_bytes(database)
        db = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
        db.row_factory = sqlite3.Row
        events = [{**dict(row), "data": json.loads(row["data"])} for row in db.execute(
            "SELECT seq,task_id,kind,data,created FROM events WHERE thread_id=? ORDER BY seq", (DEMO_THREAD,))]
        evaluation = db.execute("SELECT payload FROM research_items WHERE thread_id=? AND id=?", (DEMO_THREAD, "research_8db00e9a8ba84dec9b12")).fetchone()
        evaluation_rows = json.loads(evaluation["payload"])["summary"]
        db.close()

    messages = [{key: m[key] for key in ("id", "seq", "task_id", "role", "text", "created")}
                for m in s["messages"] if m["role"] in ("user", "assistant")]
    turns = []
    for message in messages:
        if message["role"] == "user":
            turns.append({"id": f"turn-{len(turns) + 1}", "title": TITLES[len(turns)] if len(turns) < len(TITLES) else "Follow-up",
                          "created": message["created"], "messages": [], "questions": [], "activity": [], "outputs": []})
        assert turns
        turns[-1]["messages"].append(message)
    owner = {}
    for index, turn in enumerate(turns):
        until = turns[index + 1]["created"] if index + 1 < len(turns) else "9999"
        for task in s["tasks"]:
            if turn["created"] <= task["created"] < until:
                owner[task["id"]] = turn
        for message in turn["messages"]:
            owner[message["task_id"]] = turn
    for turn in turns:
        models = {task.get("answered_by") or task.get("model") for task in s["tasks"] if owner.get(task["id"]) is turn}
        turn["model"] = ", ".join(sorted(m for m in models if m))
    for q in s["questions"]:
        p = q["payload"]
        owner[q["task_id"]]["questions"].append({
            **{key: q[key] for key in ("id", "title", "status", "response", "created")},
            "why": p.get("why", ""), "recommendation": p.get("recommendation", ""),
            "options": [{k: option.get(k, "") for k in ("label", "description")} for option in p.get("options", [])],
            "brief": {k: v for k, v in (p.get("design_brief") or {}).items() if k in
                      ("batch_size", "length_range", "generator_constraints", "post_generation_checks", "deliverables")}})
    documents = {a["id"]: {key: a[key] for key in ("id", "title", "content", "version")} for a in s["artifacts"]}
    for event in events:
        turn = owner.get(event["task_id"])
        if not turn:
            continue
        d = event["data"]
        if event["kind"] in ("tool.started", "tool.completed", "tool.failed", "agent.commentary"):
            # Do not export tool arguments, engine context, prompts, tokens or raw errors.
            row = {"id": f"event-{event['seq']}", "kind": event["kind"], "created": event["created"]}
            if event["kind"] == "agent.commentary":
                row["text"] = d.get("text", "")
            else:
                row["name"] = d.get("name", "")
                row["summary"] = d.get("summary", "") if event["kind"] == "tool.completed" else ""
            turn["activity"].append(row)
        if event["kind"] == "artifact.updated" and d.get("id") in documents:
            doc = documents[d["id"]]
            if not any(o.get("document_id") == doc["id"] for o in turn["outputs"]):
                turn["outputs"].append({"kind": "document", "title": doc["title"], "document_id": doc["id"],
                                        "saved_version": d["version"], "current_version": doc["version"]})
    for item in s["research_items"]:
        if item["kind"] in ("generation", "evaluation", "formulation"):
            owner[item["task_id"]]["outputs"].append({"kind": item["kind"], "id": item["id"],
                "title": item["title"], "summary": item["summary"]})
    for turn in turns:
        if any(e.get("name") == "design_expression_insert" and e["kind"] == "tool.completed" for e in turn["activity"]):
            turn["outputs"].append({"kind": "plasmid", "title": "Designed 1S + 038 plasmid", "href": BASE + "plasmid.html"})
        if any(e.get("name") == "synthesis_order_form" and e["kind"] == "tool.completed" for e in turn["activity"]):
            turn["outputs"].append({"kind": "synthesis", "title": "Chemical synthesis diagram and specifications", "href": BASE + "synthesis.html"})
    sources = {row["id"]: {key: row.get(key) for key in ("id", "title", "url", "doi", "year")} for row in s["sources"]}
    data = {"schema": "ampilot.public-conversation.v1", "title": "A food-contact film, two production routes",
            "date": "13 November 2026", "status": "completed", "turns": turns, "sources": sources,
            "documents": documents, "candidates": list(csv.DictReader((Path(output).parent / "candidates.csv").open())),
            "evaluation": [{key: row.get(key) for key in ("candidate_id", "length", "formal_charge", "charge", "hydrophobic_fraction", "mass_da", "hydrophobic_moment_alpha_proxy")}
                           for row in evaluation_rows],
            "notice": "The actual user messages, agent replies and question choices from a completed AMPilot run. Technical corrections are retained. Saved documents open at their latest corrected version. Diagrams were prepared from the saved data for presentation. No laboratory experiment was performed.",
            "files": {"file_43eeffb08b1a4ca989e6": BASE + "candidates.csv",
                      "file_f68ce032de5b4dd5becb": "https://qb3.berkeley.edu/facility/qb3-macrolab/addgene-plasmids/",
                      "file_569f0779235e4d5396f0": BASE + "AMP-e5ad37-038.ecoli-lic.designed.gb"}}
    encoded = json.dumps(data, ensure_ascii=False, indent=2)
    assert not re.search(r"/Users/|api_key|Bearer |session_cookie|engine\.context|engine\.request", encoded, re.I)
    assert not re.search(r"[\u3400-\u9fff]", " ".join(m["text"] for m in messages)), "Review non-English original messages before publishing"
    assert sum(len(t["messages"]) for t in turns) == len(messages)
    Path(output).write_text(encoded)
    print(f"Exported {len(messages)} original messages, {len(turns)} turns, {sum(len(t['questions']) for t in turns)} question cards")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    export(args.snapshot, args.checkpoint, args.output)
