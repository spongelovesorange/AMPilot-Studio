"""Recovery only treats a committed, current version as reusable."""
from __future__ import annotations

import hashlib
import json


def call_key(name, args):
    # Arguments can contain private text. Persist only a fingerprint alongside
    # the application's existing, redacted tool.started event.
    raw = json.dumps([name, args], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def saved_versions(snapshot, lineage):
    """Only list identifiers and versions. Never replay a stale document as a save."""
    records = {item["id"]: {"id": item["id"], "kind": item["kind"], "version": item["version"]}
               for item in snapshot.get("research_items", []) if item.get("task_id") in lineage}
    receipts = {(row.get("artifact_id"), row.get("version")): row for row in snapshot.get("deliveries", [])
                if row.get("task_id") in lineage and row.get("status") in {"saved", "review_required"}}
    for doc in snapshot.get("artifacts", []):
        if doc.get("agent_task_id") not in lineage or doc.get("last_edited_by") != "agent":
            continue
        receipt = receipts.get((doc["id"], doc["version"]), {})
        records[doc["id"]] = {"id": doc["id"], "kind": "document", "version": doc["version"],
                              "status": "stale" if doc.get("stale") else receipt.get("status", "unconfirmed")}
    return records


def committed_calls(store, thread_id, lineage, snapshot):
    """Map exact calls to their own durable writes, including a mid-call restart.

    Mutations are serial. A single call can save more than one object. A
    started event alone, a failed attempt, or a plan reference is never proof
    that the requested operation was committed.
    """
    records = saved_versions(snapshot, lineage)
    if not records:
        return {}
    committed = {}
    with store.connect() as db:
        for parent in lineage:
            pending = None
            saved = []
            for event in db.execute("""
                SELECT kind,data FROM events WHERE thread_id=? AND task_id=? AND kind IN
                    ('tool.started','tool.completed','tool.failed','research.updated','artifact.updated')
                ORDER BY seq
            """, (thread_id, parent)):
                kind = event["kind"]
                data = json.loads(event["data"])
                if kind == "tool.started":
                    saved = []
                    # Older events can still match if redaction left their
                    # arguments unchanged. Never infer a match from a title.
                    pending = data.get("call_key") or call_key(data.get("name"), data.get("arguments"))
                elif kind in ("tool.completed", "tool.failed"):
                    if pending and saved and kind == "tool.completed":
                        committed.setdefault(pending, saved)
                    pending = None
                elif pending:
                    record = records.get(data.get("id"))
                    if (not record or data.get("version") != record["version"]
                            or record.get("status", "saved") not in ("saved", "review_required")):
                        # Do not return a successful subset of a multi-object write.
                        pending = None
                    else:
                        saved.append(record)
            if pending and saved:
                committed.setdefault(pending, saved)
    return committed
