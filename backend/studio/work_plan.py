"""A revisable work ledger, not a scientific stage machine.

Statuses describe the agent's work. They never certify a biological result,
grant permission, or determine which tool may run next.
"""
from __future__ import annotations

from uuid import uuid4

STATUSES = {"planned", "in_progress", "waiting_for_user", "completed", "blocked", "deferred", "superseded"}


def revise_work_items(items, previous, owned):
    if not isinstance(items, list) or len(items) > 12:
        raise ValueError("Use at most 12 focused work items; these are revisable tasks, not mandatory stages.")
    old_by_id = {w["id"]: w for w in previous if w.get("id")}
    updated, seen, changes = [], set(), []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
            raise ValueError("Each work item needs a readable title.")
        if item.get("status") not in STATUSES:
            raise ValueError("Unknown work-item status.")
        old = old_by_id.get(item.get("id"))
        if old is None and not item.get("id"):
            matches = [w for w in previous if w.get("title") == item["title"]]
            old = matches[0] if len(matches) == 1 else None
        ident = item.get("id") or (old or {}).get("id") or "work_" + uuid4().hex[:12]
        if not isinstance(ident, str) or not ident.strip() or ident in seen:
            raise ValueError("Work-item IDs must be nonempty and unique in the plan.")
        seen.add(ident)
        row = {**(old or {}), **item, "id": ident}
        if row.get("scope", "current_request") not in {"current_request", "ongoing"}:
            raise ValueError("Work scope must be current_request or ongoing.")
        refs = row.get("result_ids", [])
        if not isinstance(refs, list) or any(not isinstance(r, str) or r not in owned for r in refs):
            raise ValueError("A plan result must reference an existing saved document, analysis, source, decision or file in this research. Failed saves have no result ID.")
        # Preserve previous result links on a reopened item unless explicitly
        # replaced. Older payloads also remain in research_item_versions.
        row["result_ids"] = list(dict.fromkeys(refs))
        updated.append(row)
        if old and old["status"] != row["status"]:
            changes.append({"id": ident, "title": row["title"], "from": old["status"], "to": row["status"], "reason": row.get("note", "")})
    return updated, changes
