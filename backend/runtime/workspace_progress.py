"""Completion reported by the workspace, separate from the existence of saved work."""
from __future__ import annotations

import re


def bare_continuation(text: str) -> bool:
    return bool(re.fullmatch(r"(?:continue|go on|next|继续|下一步|往下|接着来)[.!?。！？]*",
                             text.strip(), flags=re.IGNORECASE))


def _current_report(snapshot):
    """A status card, plain note or unconfirmed write is not a delivered report."""
    docs = {doc["id"]: doc for doc in snapshot.get("artifacts", [])}
    # A later rejection for the same document version takes precedence
    # over an earlier success. A user review is not a delivery receipt.
    seen = set()
    for receipt in reversed(snapshot.get("deliveries", [])):
        if receipt.get("delivery_kind") != "illustrated_report":
            continue
        doc = docs.get(receipt.get("artifact_id"))
        if (not doc or doc.get("stale") or not doc.get("version")
                or doc["version"] != receipt.get("version") or doc["id"] in seen):
            continue
        seen.add(doc["id"])
        review = (doc.get("review") or {}).get("status")
        if (receipt.get("status") == "saved"
                and review not in {"context_changed", "legacy_unknown", "document_changed"}):
            return True
    return False


def workspace_progress(snapshot):
    """Return completion states without rewriting events, user choices or saved files.

    The terminal group is a summary of the applicable work. Parallel results in
    earlier groups remain independent. A recorded item that cannot count yet is
    kept with its evidence and a reason, so clients need not infer completion
    from the presence of a document or from a task's terminal status.
    """
    stages = snapshot.get("pipeline", [])
    earlier = any(row["phase"] != "handoff" and row.get("applicable", True) and not row["done"]
                  for row in stages)
    open_in_group = any(row["phase"] == "handoff" and row["key"] != "handoff"
                        and row.get("applicable", True) and not row["done"] for row in stages)
    pending = any(row.get("status") == "pending" for key in ("questions", "proposals")
                  for row in snapshot.get(key, []))
    report = _current_report(snapshot)
    rows = []
    for stage in stages:
        row = dict(stage)
        recorded = bool(row.get("recorded", row["done"]))
        reason = None
        if row["phase"] == "handoff" and row.get("applicable", True):
            if earlier:
                reason = ("earlier_steps", "前面的适用步骤尚未完成。", "Earlier steps are still open.")
            elif pending:
                reason = ("pending_input", "还有待你确认的问题或建议。", "A question or proposal still needs your input.")
            elif row["key"] == "handoff":
                if open_in_group:
                    reason = ("open_group", "本组还有未完成项。", "Another step in this group is still open.")
                elif recorded and not report:
                    reason = ("no_current_report", "已保存文档，尚无符合条件的当前报告。",
                              "A document was saved. No current report has a confirmed delivery.")
        row["recorded"] = recorded
        if reason:
            row["done"] = False
            row["blocked_reason"], row["open_because_zh"], row["open_because_en"] = reason
        if row["key"] == "handoff" and row["done"]:
            row.update(evidence="当前报告已保存", evidence_zh="当前报告已保存",
                       evidence_en="The current report was saved.")
        rows.append(row)
    return rows
