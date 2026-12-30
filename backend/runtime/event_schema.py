from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import uuid
from typing import Any, Literal


EVENT_SCHEMA_VERSION = "ampstudio.event.v1"

EventSeverity = Literal["info", "warning", "error", "success"]
EventVisibility = Literal["user", "debug", "hidden"]
EventStatus = Literal[
    "queued",
    "running",
    "success",
    "failed",
    "skipped",
    "blocked",
    "completed",
    "needs_user",
    "needs_human",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass
class ArtifactRef:
    artifact_id: str
    artifact_type: str
    title: str
    summary: str = ""
    href: str = ""

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            {
                "artifact_id": self.artifact_id,
                "artifact_type": self.artifact_type,
                "title": self.title,
                "summary": self.summary,
                "href": self.href,
            }
        )


@dataclass
class ToolTrace:
    run_id: str
    tool_name: str
    tool_type: str
    display_title: str
    input_summary: str = ""
    status: EventStatus = "queued"
    trace_id: str = field(default_factory=lambda: f"trace_{uuid.uuid4().hex}")
    step_id: str = ""
    input_redacted: bool = True
    started_at: str = field(default_factory=utc_now_iso)
    ended_at: str | None = None
    duration_ms: int | None = None
    result_summary: str = ""
    result_count: int | None = None
    citations: list[dict[str, Any]] = field(default_factory=list)
    artifact_ids: list[str] = field(default_factory=list)
    error: str = ""
    retry_count: int = 0
    user_visible: bool = True
    raw_debug_path: str = ""

    def complete(
        self,
        *,
        status: EventStatus = "success",
        result_summary: str = "",
        result_count: int | None = None,
        error: str = "",
    ) -> "ToolTrace":
        self.status = status
        self.ended_at = utc_now_iso()
        self.result_summary = result_summary or self.result_summary
        self.result_count = result_count if result_count is not None else self.result_count
        self.error = error
        try:
            start = datetime.fromisoformat(self.started_at.replace("Z", "+00:00"))
            end = datetime.fromisoformat(self.ended_at.replace("Z", "+00:00"))
            self.duration_ms = max(0, int((end - start).total_seconds() * 1000))
        except Exception:
            self.duration_ms = None
        return self

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            {
                "trace_id": self.trace_id,
                "run_id": self.run_id,
                "step_id": self.step_id,
                "tool_name": self.tool_name,
                "tool_type": self.tool_type,
                "display_title": self.display_title,
                "input_summary": self.input_summary,
                "input_redacted": self.input_redacted,
                "status": self.status,
                "started_at": self.started_at,
                "ended_at": self.ended_at,
                "duration_ms": self.duration_ms,
                "result_summary": self.result_summary,
                "result_count": self.result_count,
                "citations": self.citations,
                "artifact_ids": self.artifact_ids,
                "error": self.error,
                "retry_count": self.retry_count,
                "user_visible": self.user_visible,
                "raw_debug_path": self.raw_debug_path,
            }
        )


@dataclass
class ReasoningBrief:
    goal: str = ""
    plan: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    evidence_considered: list[str] = field(default_factory=list)
    decision_logic_summary: list[str] = field(default_factory=list)
    uncertainty_ledger: list[str] = field(default_factory=list)
    next_action: str = ""

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            {
                "goal": self.goal,
                "plan": self.plan,
                "assumptions": self.assumptions,
                "evidence_considered": self.evidence_considered,
                "decision_logic_summary": self.decision_logic_summary,
                "uncertainty_ledger": self.uncertainty_ledger,
                "next_action": self.next_action,
                "visibility_note": "Visible summary only; hidden chain-of-thought is not exposed.",
            }
        )


@dataclass
class AmpEvent:
    type: str
    run_id: str
    title: str
    summary: str = ""
    node: str = ""
    step_id: str = ""
    status: EventStatus = "running"
    payload: dict[str, Any] = field(default_factory=dict)
    sid: str = ""
    project_id: str = ""
    artifact_refs: list[dict[str, Any]] = field(default_factory=list)
    parent_event_id: str | None = None
    visibility: EventVisibility = "user"
    severity: EventSeverity = "info"
    timestamp: str = field(default_factory=utc_now_iso)
    event_id: str = field(default_factory=lambda: f"evt_{uuid.uuid4().hex}")
    schema_version: str = EVENT_SCHEMA_VERSION

    @classmethod
    def create(
        cls,
        *,
        type: str,
        run_id: str,
        title: str,
        summary: str = "",
        node: str = "",
        step_id: str = "",
        status: EventStatus = "running",
        payload: dict[str, Any] | None = None,
        sid: str = "",
        project_id: str = "",
        artifact_refs: list[dict[str, Any]] | None = None,
        parent_event_id: str | None = None,
        visibility: EventVisibility = "user",
        severity: EventSeverity = "info",
    ) -> "AmpEvent":
        return cls(
            type=type,
            run_id=run_id,
            title=title,
            summary=summary,
            node=node,
            step_id=step_id or node,
            status=status,
            payload=payload or {},
            sid=sid or run_id,
            project_id=project_id or sid or run_id,
            artifact_refs=artifact_refs or [],
            parent_event_id=parent_event_id,
            visibility=visibility,
            severity=severity,
        )

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            {
                "schema_version": self.schema_version,
                "event_id": self.event_id,
                "run_id": self.run_id,
                "project_id": self.project_id,
                "sid": self.sid,
                "timestamp": self.timestamp,
                "type": self.type,
                "node": self.node,
                "step_id": self.step_id,
                "status": self.status,
                "title": self.title,
                "summary": self.summary,
                "payload": self.payload,
                "artifact_refs": self.artifact_refs,
                "parent_event_id": self.parent_event_id,
                "visibility": self.visibility,
                "severity": self.severity,
            }
        )
