from __future__ import annotations

import json
from pathlib import Path
from runtime.file_lock import PathLock
from typing import Any

from runtime.event_schema import utc_now_iso


class RunStore:
    """Small JSON-backed run index for local AMP Studio sessions."""

    def __init__(self, path: str | Path = ".amp_runtime/runs.json") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = PathLock(self.path)

    def _read(self) -> dict[str, Any]:
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except FileNotFoundError:
            payload = {"schema": "ampstudio.runs.v1", "runs": {}}
        except json.JSONDecodeError as exc:
            raise ValueError("The research index is malformed. Restore a valid copy before writing; the existing file has been preserved.") from exc
        if not isinstance(payload, dict):
            raise ValueError("The research index is invalid. The existing file has been preserved.")
        payload.setdefault("schema", "ampstudio.runs.v1")
        payload.setdefault("runs", {})
        return payload

    def _write(self, payload: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def upsert_run(
        self,
        run_id: str,
        *,
        project_id: str | None = None,
        mode: str = "design",
        status: str = "running",
        user_goal: str = "",
        active_step: str = "",
        plan: list[str] | None = None,
        artifacts: list[dict[str, Any]] | None = None,
        errors: list[str] | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock:
            payload = self._read()
            runs = payload.setdefault("runs", {})
            current = runs.get(run_id, {})
            created_at = current.get("created_at") or now
            next_run = {
                **current,
                "schema": "ampstudio.run.v1",
                "run_id": run_id,
                "project_id": project_id or current.get("project_id") or run_id,
                "mode": mode or current.get("mode") or "design",
                "status": status or current.get("status") or "running",
                "user_goal": user_goal or current.get("user_goal") or "",
                "plan": plan if plan is not None else current.get("plan", []),
                "active_step": active_step or current.get("active_step") or "",
                "artifacts": artifacts if artifacts is not None else current.get("artifacts", []),
                "errors": errors if errors is not None else current.get("errors", []),
                "created_at": created_at,
                "updated_at": now,
            }
            runs[run_id] = next_run
            self._write(payload)
            return next_run

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._read().get("runs", {}).get(run_id)
        if run and run.get("deleted_at"):
            return None
        return run

    def list_runs(self, *, limit: int = 100, include_deleted: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            rows = list(self._read().get("runs", {}).values())
        if not include_deleted:
            rows = [row for row in rows if not row.get("deleted_at")]
        rows.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
        return rows[:limit]

    def count_runs(self, *, include_deleted: bool = False) -> int:
        with self._lock:
            rows = list(self._read().get("runs", {}).values())
        if not include_deleted:
            rows = [row for row in rows if not row.get("deleted_at")]
        return len(rows)

    def rename_run(self, run_id: str, title: str) -> dict[str, Any] | None:
        clean_title = str(title or "").strip()[:140]
        if not clean_title:
            raise ValueError("missing title")
        now = utc_now_iso()
        with self._lock:
            payload = self._read()
            runs = payload.setdefault("runs", {})
            current = runs.get(run_id)
            if not current or current.get("deleted_at"):
                return None
            next_run = {**current, "title": clean_title, "updated_at": now}
            runs[run_id] = next_run
            self._write(payload)
            return next_run

    def delete_run(self, run_id: str) -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._lock:
            payload = self._read()
            runs = payload.setdefault("runs", {})
            current = runs.get(run_id)
            if not current or current.get("deleted_at"):
                return None
            next_run = {**current, "deleted_at": now, "updated_at": now}
            runs[run_id] = next_run
            self._write(payload)
            return next_run
