from __future__ import annotations

import json
from pathlib import Path
from runtime.file_lock import PathLock
from typing import Any

from runtime.event_schema import EVENT_SCHEMA_VERSION, AmpEvent


class EventStore:
    """Append-only local event log for replayable AMP Studio runs."""

    def __init__(self, path: str | Path = ".amp_runtime/events.jsonl") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = PathLock(self.path)

    def append(self, event: AmpEvent | dict[str, Any]) -> dict[str, Any]:
        row = event.to_dict() if isinstance(event, AmpEvent) else dict(event)
        row.setdefault("schema_version", EVENT_SCHEMA_VERSION)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def list_events(
        self,
        *,
        run_id: str | None = None,
        visibility: str | None = None,
        include_legacy: bool = False,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if not self.path.exists():
            return rows
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                is_modern = row.get("schema_version") == EVENT_SCHEMA_VERSION
                if not is_modern and not include_legacy:
                    continue
                event_run_id = str(row.get("run_id") or row.get("sid") or "")
                if run_id and event_run_id != run_id:
                    continue
                if visibility and str(row.get("visibility") or "user") != visibility:
                    continue
                rows.append(row)
        if limit > 0:
            rows = rows[-limit:]
        return rows

    def replay(self, run_id: str, *, include_debug: bool = False, limit: int = 2000) -> dict[str, Any]:
        events = self.list_events(run_id=run_id, include_legacy=False, limit=limit)
        if not include_debug:
            events = [event for event in events if event.get("visibility") != "debug"]
        return {
            "schema": "ampstudio.event_replay.v1",
            "run_id": run_id,
            "event_count": len(events),
            "events": events,
        }
