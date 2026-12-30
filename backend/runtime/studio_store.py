"""Transactional, versioned state for the conversational AMPilot workspace."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from runtime.project_paths import workspace_root as runtime_root
from runtime.source_evidence import merge_source_evidence
from runtime.workspace_progress import bare_continuation, workspace_progress
from runtime.reply_prompt import (discussion_history, latest_prompt, navigation_footer,
                                  option_key, published_card_issues, reply_prompt)
from studio.evidence_groups import normalize_source_coverage


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:20]}"


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


class Conflict(ValueError):
    pass


class UsageLimit(ValueError):
    pass


SCHEMA_SQL = """
                CREATE TABLE IF NOT EXISTS projects (
                  id TEXT PRIMARY KEY, title TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
                  version INTEGER NOT NULL DEFAULT 1, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS threads (
                  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
                  title TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
                  revision INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  client_id TEXT NOT NULL, status TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
                  created TEXT NOT NULL, updated TEXT NOT NULL, UNIQUE(thread_id,client_id));
                CREATE TABLE IF NOT EXISTS messages (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
                  thread_id TEXT NOT NULL REFERENCES threads(id), task_id TEXT REFERENCES tasks(id),
                  role TEXT NOT NULL, text TEXT NOT NULL, status TEXT NOT NULL,
                  attachment_ids TEXT NOT NULL DEFAULT '[]', created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL REFERENCES threads(id),
                  task_id TEXT, kind TEXT NOT NULL, data TEXT NOT NULL, created TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS events_thread_cursor ON events(thread_id,seq);
                CREATE INDEX IF NOT EXISTS messages_thread_cursor ON messages(thread_id,seq);
                CREATE TABLE IF NOT EXISTS artifacts (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  title TEXT NOT NULL, kind TEXT NOT NULL, content TEXT NOT NULL,
                  version INTEGER NOT NULL DEFAULT 1, stale INTEGER NOT NULL DEFAULT 0, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS artifact_versions (
                  artifact_id TEXT NOT NULL REFERENCES artifacts(id), version INTEGER NOT NULL,
                  content TEXT NOT NULL, author TEXT NOT NULL, created TEXT NOT NULL,
                  PRIMARY KEY(artifact_id,version));
                CREATE TABLE IF NOT EXISTS document_review_baselines (
                  artifact_id TEXT PRIMARY KEY REFERENCES artifacts(id), document_version INTEGER NOT NULL,
                  basis TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS document_reviews (
                  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
                  artifact_id TEXT NOT NULL REFERENCES artifacts(id), document_version INTEGER NOT NULL,
                  note TEXT NOT NULL, basis TEXT NOT NULL, created TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS document_reviews_artifact ON document_reviews(artifact_id,seq);
                CREATE TABLE IF NOT EXISTS document_review_requests (
                  thread_id TEXT NOT NULL REFERENCES threads(id), client_id TEXT NOT NULL,
                  request TEXT NOT NULL, review_id TEXT NOT NULL REFERENCES document_reviews(id),
                  PRIMARY KEY(thread_id,client_id));
                CREATE TABLE IF NOT EXISTS sources (
                  id TEXT NOT NULL, thread_id TEXT NOT NULL REFERENCES threads(id),
                  payload TEXT NOT NULL, PRIMARY KEY(thread_id,id));
                CREATE TABLE IF NOT EXISTS attachments (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  name TEXT NOT NULL, path TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS proposals (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id), task_id TEXT,
                  title TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL,
                  status TEXT NOT NULL, base_revision INTEGER NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS decisions (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  proposal_id TEXT, title TEXT NOT NULL, payload TEXT NOT NULL,
                  revoked INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS decision_requests (
                  thread_id TEXT NOT NULL REFERENCES threads(id), client_id TEXT NOT NULL,
                  request TEXT NOT NULL, decision_id TEXT NOT NULL REFERENCES decisions(id),
                  PRIMARY KEY(thread_id,client_id));
                CREATE TABLE IF NOT EXISTS measurements (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  attachment_id TEXT NOT NULL, row_index INTEGER NOT NULL,
                  payload TEXT NOT NULL, created TEXT NOT NULL,
                  UNIQUE(thread_id,attachment_id,row_index));
                CREATE TABLE IF NOT EXISTS research_items (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  kind TEXT NOT NULL, title TEXT NOT NULL, summary TEXT NOT NULL,
                  payload TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                  task_id TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS research_item_versions (
                  item_id TEXT NOT NULL REFERENCES research_items(id), version INTEGER NOT NULL,
                  payload TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(item_id,version));
                CREATE TABLE IF NOT EXISTS research_edit_requests (
                  thread_id TEXT NOT NULL REFERENCES threads(id), client_id TEXT NOT NULL,
                  request TEXT NOT NULL, response TEXT NOT NULL, created TEXT NOT NULL,
                  PRIMARY KEY(thread_id,client_id));
                CREATE TABLE IF NOT EXISTS researcher_notes (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
                  title TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, basis TEXT NOT NULL,
                  related_item_id TEXT, status TEXT NOT NULL DEFAULT 'active',
                  version INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS researcher_note_versions (
                  note_id TEXT NOT NULL REFERENCES researcher_notes(id), version INTEGER NOT NULL,
                  payload TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(note_id,version));
                CREATE TABLE IF NOT EXISTS questions (
                  id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id), task_id TEXT NOT NULL,
                  title TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL,
                  response TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS research_library (
                  id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE VIRTUAL TABLE IF NOT EXISTS research_library_fts USING fts5(id UNINDEXED,title,body);
            """


# The states a turn can be picked up from. "interrupted" is the one recover() writes when the
# service restarts, and it was missing here while recover() told the researcher "Your work is
# saved; you can retry." -- so the message promised a path the code refused and the interface
# offered no button at all. Four tasks sat in that state on the production server. Named once
# because the same list is read by the API and by the interface, and it was three copies.
RESUMABLE = frozenset({"failed", "cancelled", "interrupted"})


class StudioStore:
    def __init__(self, path: str | Path | None = None, *, limited=False):
        self.limited = limited
        self.path = Path(path or runtime_root() / "studio.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            # The schema is versioned in the database itself -- PRAGMA user_version -- so a
            # database can say which one it is at, a newer one refuses to be opened by older
            # code, and a change that is not "add a nullable column" has somewhere to live.
            # See runtime/schema.py for why this is not Alembic.
            from runtime import schema
            schema.register_initial_sql(SCHEMA_SQL)
            schema.migrate(db)
            db.execute("INSERT OR IGNORE INTO projects(id,title,updated) VALUES(?,?,?)", ("local", "My research", now()))

    @contextmanager
    def connect(self, write: bool = False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        # Connection setup, not schema: a persistent mode cannot be set inside the
        # transaction a migration runs in, and it is a property of how this process talks to
        # the file rather than of what the file contains.
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=15000")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def require(db, table: str, ident: str, thread_id: str | None = None, *, include_deleted=False):
        assert table in {"threads", "tasks", "artifacts", "attachments", "proposals", "decisions", "projects", "research_items", "questions", "researcher_notes"}
        row = db.execute(f"SELECT * FROM {table} WHERE id=?", (ident,)).fetchone()
        if not row or (thread_id is not None and row["thread_id"] != thread_id):
            raise KeyError("Record not found")
        parent = ident if table == "threads" else row["thread_id"] if "thread_id" in row.keys() else None
        if parent and not include_deleted:
            if not db.execute("SELECT 1 FROM threads WHERE id=? AND trashed_at IS NULL", (parent,)).fetchone():
                raise KeyError("Record not found")
        return dict(row)

    @staticmethod
    def event(db, thread_id: str, kind: str, data: dict, task_id: str | None = None):
        db.execute("INSERT INTO events(thread_id,task_id,kind,data,created) VALUES(?,?,?,?,?)", (thread_id, task_id, kind, encode(data), now()))
        db.execute("UPDATE threads SET updated=? WHERE id=?", (now(), thread_id))

    def list_projects(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM projects ORDER BY updated DESC")]

    def save_project(self, title: str, project_id: str | None = None, notes: str = "", version: int | None = None):
        with self.connect(True) as db:
            if project_id:
                row = self.require(db, "projects", project_id)
                if version != row["version"]:
                    raise Conflict("The project has changed. Refresh before saving.")
                db.execute("UPDATE projects SET title=?,notes=?,version=version+1,updated=? WHERE id=?", (title, notes, now(), project_id))
            else:
                project_id = uid("project")
                db.execute("INSERT INTO projects(id,title,notes,updated) VALUES(?,?,?,?)", (project_id, title, notes, now()))
            return self.require(db, "projects", project_id)

    def create_thread(self, title: str = "New research", project_id: str = "local"):
        ident, stamp = uid("thread"), now()
        with self.connect(True) as db:
            self.require(db, "projects", project_id)
            db.execute("INSERT INTO threads(id,project_id,title,created,updated) VALUES(?,?,?,?,?)", (ident, project_id, title[:140], stamp, stamp))
            return self.require(db, "threads", ident)

    def list_threads(self, query: str = "", project_id: str = "", limit: int = 100):
        with self.connect() as db:
            return [dict(r) for r in db.execute("""SELECT t.*,
                (SELECT status FROM tasks WHERE thread_id=t.id ORDER BY created DESC LIMIT 1) AS status
                FROM threads t WHERE archived=0 AND trashed_at IS NULL AND (?='' OR project_id=?) AND
                (?='' OR title LIKE ? OR EXISTS(SELECT 1 FROM messages m WHERE m.thread_id=t.id AND m.text LIKE ?))
                ORDER BY updated DESC LIMIT ?""", (project_id, project_id, query, "%"+query+"%", "%"+query+"%", min(limit,250)))]

    def update_thread(self, thread_id: str, title: str | None = None, archived: bool | None = None):
        with self.connect(True) as db:
            row = self.require(db, "threads", thread_id)
            db.execute("UPDATE threads SET title=?,archived=?,updated=? WHERE id=?", (title[:140] if title else row["title"], int(archived) if archived is not None else row["archived"], now(), thread_id))
            return self.require(db, "threads", thread_id)

    def trash_thread(self, thread_id):
        with self.connect(True) as db:
            row = self.require(db, "threads", thread_id, include_deleted=True)
            if row["trashed_at"]:
                return {"deleted": True, "cancelled_task_ids": []}
            ids = self._cancel(db, thread_id, "This research was moved to Trash.")
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (now(), thread_id))
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET trashed_at=?,revision=revision+1 WHERE id=?", (now(), thread_id))
            return {"deleted": True, "cancelled_task_ids": ids}

    def list_trash(self):
        """Everything hidden from the research list, in the one place that can restore it.

        Archiving was a one-way door: the listing filters archived=0, and this query only
        looked at trashed_at, so a thread archived through the API appeared in neither and
        was reachable only by its URL. restore_thread already clears both flags, so the
        recovery view just had to be able to see them.
        """
        with self.connect() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,title,trashed_at,project_id,updated,"
                "CASE WHEN trashed_at IS NOT NULL THEN 'trashed' ELSE 'archived' END AS state "
                "FROM threads WHERE trashed_at IS NOT NULL OR archived=1 "
                "ORDER BY COALESCE(trashed_at,updated) DESC LIMIT 250")]

    def restore_thread(self, thread_id):
        with self.connect(True) as db:
            self.require(db, "threads", thread_id, include_deleted=True)
            db.execute("UPDATE threads SET trashed_at=NULL,archived=0,updated=? WHERE id=?", (now(), thread_id))
            return self.require(db, "threads", thread_id)

    def snapshot(self, thread_id: str, compact: bool = False):
        with self.connect() as db:
            db.execute("BEGIN")
            thread = self.require(db, "threads", thread_id)
            result = {"thread": thread, "project": self.require(db, "projects", thread["project_id"])}
            for table in ("messages", "tasks", "artifacts", "attachments", "proposals", "decisions", "measurements"):
                order = "seq" if table == "messages" else ("updated" if table == "artifacts" else "created")
                rows = [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE thread_id=? ORDER BY {order}", (thread_id,))]
                for row in rows:
                    if "payload" in row:
                        row["payload"] = json.loads(row["payload"])
                    if "attachment_ids" in row:
                        row["attachment_ids"] = json.loads(row["attachment_ids"])
                    if compact and table == "attachments":
                        payload=row["payload"]
                        if "rows" in payload:
                            payload["rows"]=payload["rows"][:30]
                        if "text" in payload:
                            payload["text"]=payload["text"][:16000]
                    row.pop("path", None)
                result[table] = rows
            if compact and any(t["status"] in RESUMABLE for t in result["tasks"]):
                # A retry owns the answer, but the user message still belongs
                # to its original attempt. Keep that link across page reloads.
                links = self._retry_links(db, thread_id)
                for task in result["tasks"]:
                    if task["id"] in links:
                        task["resumes_task_id"] = links[task["id"]]
            result["sources"] = [normalize_source_coverage(json.loads(r[0])) for r in db.execute("SELECT payload FROM sources WHERE thread_id=?", (thread_id,))]
            artifact_tasks = {}
            for event in db.execute("SELECT task_id,data FROM events WHERE thread_id=? AND kind='artifact.updated' AND task_id IS NOT NULL ORDER BY seq DESC", (thread_id,)):
                data = json.loads(event["data"])
                if data.get("author") == "agent" and data.get("id") not in artifact_tasks:
                    artifact_tasks[data["id"]] = event["task_id"]
            for artifact in result["artifacts"]:
                artifact["agent_task_id"] = artifact_tasks.get(artifact["id"])
                artifact["sequence_versions"] = self._document_sequence_versions(db, thread_id, artifact["content"])
                from runtime.studio_document_review import document_review
                artifact["review"] = document_review(db, thread_id, artifact)
                artifact["stale"] = int(bool(artifact["stale"]) or artifact["review"]["status"] in {"context_changed", "legacy_unknown"})
                # Who wrote the version now on file. A researcher's own edit is the one
                # thing in a document they own, and nothing downstream could tell it
                # from an agent save, so an edit could be silently written over or
                # ignored. change_count does not say this: it counts research context.
                artifact["last_edited_by"] = next(
                    (row[0] for row in db.execute(
                        "SELECT author FROM artifact_versions WHERE artifact_id=? ORDER BY version DESC LIMIT 1",
                        (artifact["id"],))), None)
            result["research_items"] = []
            for r in db.execute("SELECT * FROM research_items WHERE thread_id=? ORDER BY updated", (thread_id,)):
                item = dict(r)
                payload = json.loads(item.pop("payload"))
                if item["kind"] == "generation":
                    item["generation"] = {k: payload.get(k) for k in ("batch_id", "attachment_id", "requested_count", "returned_count", "generation_seconds", "internal_chunk_limit")}
                    item["generation"]["model"] = payload.get("model_provenance", {}).get("model", "TC-SRF")
                if item["kind"] == "evaluation":
                    item["attachment_id"] = payload.get("attachment_id")
                    item["candidate_ids"] = list(dict.fromkeys(c["candidate_id"] for c in payload.get("summary", []) if c.get("candidate_id")))
                if item["kind"] == "construct":
                    item["candidate_ids"] = list(dict.fromkeys(c["candidate_id"] for c in payload.get("candidate_identities", []) if c.get("candidate_id")))
                    item["has_sequence"] = bool(payload.get("sequence_record"))
                    item["sequence_role"] = (payload.get("sequence_link") or {}).get("role")
                    item["sequence_review_status"] = (payload.get("sequence_link") or {}).get("review_status")
                    item["decision_review"] = self._construct_decision_review(db, thread_id, payload)
                if item["kind"] == "formulation":
                    # A trimmed, chat-renderable summary -- not the full payload (still
                    # fetched on demand by read_research_item) -- so the researcher sees
                    # the actual compatibility call per candidate inline, without opening
                    # Materials to find out what a "formulation review" result even says.
                    item["assessments"] = [{"candidate_id": a.get("candidate_id"), "recommendation_level": a.get("recommendation_level"),
                        "uncertainty": a.get("uncertainty"), "release_fit": a.get("release_fit"), "solubility_fit": a.get("solubility_fit"),
                        "rationale_summary": a.get("rationale_summary")} for a in payload.get("assessments", [])]
                    item["source_count"] = len(payload.get("sources", []))
                    item["application_context"] = (payload.get("context") or {}).get("application_context")
                    # What the peptides meet, what has been tried there, and each
                    # candidate's own exposure. The chat card is where a researcher
                    # reads this; sending only the old six category labels is what
                    # made it a wall of "未评定".
                    item["matrices"] = payload.get("matrices", [])
                    # Whether the matrix below is the researcher's environment or saline
                    # standing in because none was recognised. The card says which.
                    for key in ("environment_recognised", "environment_inferred", "environment_choices"):
                        if key in payload:
                            item[key] = payload[key]
                    item["precedent"] = payload.get("precedent") or {}
                    item["exposure"] = payload.get("exposure", [])
                result["research_items"].append(item)
            result["researcher_notes"] = [dict(r) for r in db.execute("SELECT * FROM researcher_notes WHERE thread_id=? ORDER BY updated,id", (thread_id,))]
            last_withdrawal = db.execute("SELECT MAX(created) FROM events WHERE thread_id=? AND kind='decision.revoked'", (thread_id,)).fetchone()[0] or ""
            result["decisions_updated_at"] = max([last_withdrawal] + [d["created"] for d in result["decisions"]])
            result["plan"] = next((json.loads(r[0]) for r in db.execute("SELECT payload FROM research_items WHERE thread_id=? AND kind='plan' ORDER BY updated DESC LIMIT 1", (thread_id,))), None)
            result["questions"] = [{**dict(r), "payload":json.loads(r["payload"])} for r in db.execute("SELECT * FROM questions WHERE thread_id=? ORDER BY created", (thread_id,))]
            answer_language = {}
            replies = discussion_history(db, thread_id, result["messages"])
            if replies:
                result["discussion_replies"] = replies
                for reply in replies:
                    if reply["choice"]:
                        answer_language[reply["response_message_id"]] = reply["response"][len(reply["choice"]):].strip()
            for question in result["questions"]:
                # Through the shared matcher. This reader had it right and two later ones
                # compared the whole reply to the label, so the same reply was an answer here
                # and not an answer there.
                from studio.input_needs import the_option_they_picked
                response = question.get("response") or ""
                option = the_option_they_picked(question["payload"], response)
                if option is not None:
                    label = option.get("label") or ""
                    answer_language[question["payload"].get("source_message_id")] = response[len(label):].strip()
            for message in result["messages"]:
                if message["id"] in answer_language:
                    message["language_text"] = answer_language[message["id"]]
                    message["is_option_response"] = not message["language_text"]
            deliveries={}
            for event in db.execute("SELECT task_id,data FROM events WHERE thread_id=? AND kind='document.delivery' ORDER BY seq", (thread_id,)):
                delivery=json.loads(event["data"])
                deliveries[(event["task_id"],delivery["key"]) ]={**delivery,"task_id":event["task_id"]}
            result["deliveries"]=list(deliveries.values())
            # Where this research has got to, computed from what it holds. The
            # researcher never had to know there were stages; this is how they
            # see one is missing without being told the list in advance. It runs
            # after the deliveries are in place, because it reads them: computing
            # it earlier silently gave every stage an empty delivery list, which
            # is how a recorded production route went on reading as undecided.
            try:
                from studio.pipeline import STAGE_EVENT_KINDS, stage_status
                # Only the kinds that can mark a stage, and all of them. This was the 400 most
                # recent events of any kind, which meant a completed stage silently un-completed
                # once the conversation outgrew the window: a thread with 551 events had already
                # lost its testing-conditions milestone off the back, so the researcher watched
                # the progress line sit still while work was being done, and could not have known
                # a finished stage had dropped off. These kinds are a small fraction of the log.
                placeholders=",".join("?" * len(STAGE_EVENT_KINDS))
                recent=[{"kind":r[0],"data":r[1]} for r in db.execute(
                    f"SELECT kind,data FROM events WHERE thread_id=? AND kind IN ({placeholders}) ORDER BY seq",
                    (thread_id, *STAGE_EVENT_KINDS))]
                result["pipeline"] = stage_status(result, recent)
                # The five phases the stages group into, so the interface does not have to
                # carry its own copy of the grouping.
                from studio.pipeline import PHASES as _phases
                result["phases"] = [dict(row) for row in _phases]
                # What to do about a stage that is still open, rather than only that it is.
                # A grey dot the researcher cannot act on is what let the screening step sit
                # unstarted through 23 of 25 threads while nobody was ever asked for a bar.
                from studio.next_step import next_step, stage_questions
                from runtime.deliverable_language import chat_is_chinese
                chinese = chat_is_chinese(result["messages"])
                result["next_step"] = next_step(result, result["pipeline"], store=self,
                                                thread_id=thread_id, chinese=chinese)
                # Every open stage that carries a question, not only the one named as next.
                # What the run owes the researcher is not the same list as what the interface
                # puts at the top of the panel.
                result["stage_questions"] = stage_questions(result, result["pipeline"], store=self,
                                                            thread_id=thread_id, chinese=chinese)
            except Exception:
                result["pipeline"] = []
                result["next_step"] = None
                result["stage_questions"] = []
            # Full and compact snapshots must agree on completion. Keep the
            # underlying records intact, including work saved out of order.
            result["pipeline"] = workspace_progress(result)
            if compact:
                last = result["messages"][-1] if result["messages"] else {}
                issues = published_card_issues(db, thread_id, last.get("task_id"), last.get("text"))
                prompt = result["reply_prompt"] = reply_prompt({**result, "card_delivery_issues": issues})
                # Old messages retain their original text. Only identify a
                # redundant navigation suffix when its own event confirms it.
                if prompt and (footer := navigation_footer(result["messages"][-1]["text"])):
                    if db.execute("""SELECT 1 FROM events WHERE thread_id=? AND task_id=?
                                     AND kind='answer.next_step_named' LIMIT 1""",
                                  (thread_id, prompt["task_id"])).fetchone():
                        prompt["automatic_footer"] = footer
            result["map_views"]=[{**json.loads(e["data"]),"task_id":e["task_id"]} for e in db.execute("SELECT task_id,data FROM events WHERE thread_id=? AND kind='sequence.map.opened' ORDER BY seq",(thread_id,))]
            # Milestones reach the conversation while the turn is still running,
            # so a long turn shows its actual results instead of only a spinner.
            result["milestones"]=[{**json.loads(e["data"]),"task_id":e["task_id"],"created":e["created"]}
                for e in db.execute("SELECT task_id,data,created FROM events WHERE thread_id=? AND kind='research.milestone' ORDER BY seq",(thread_id,))]
            result["execution_steps"] = [{**json.loads(e["data"]), "task_id": e["task_id"]}
                for e in db.execute("SELECT task_id,data FROM events WHERE thread_id=? AND kind='turn.step_scope' ORDER BY seq", (thread_id,))]
            result["cursor"] = db.execute("SELECT COALESCE(MAX(seq),0) FROM events WHERE thread_id=?", (thread_id,)).fetchone()[0]
            activity=db.execute("SELECT * FROM events WHERE thread_id=? AND kind IN ('tool.started','tool.completed','tool.failed','engine.started','agent.commentary','research.progress') ORDER BY seq DESC LIMIT 60",(thread_id,)).fetchall()
            result["activity"]=[{**dict(row),"data":json.loads(row["data"])} for row in reversed(activity)]
            return result

    def save_researcher_note(self, thread_id, title, kind, text, basis="", related_item_id=None, status="active", note_id=None, version=None):
        """Researcher-owned context. No agent tool can create or rewrite these records."""
        title, text, basis = title.strip(), text.strip(), basis.strip()
        if not title or len(title) > 120 or not text or len(text) > 3000 or len(basis) > 1000:
            raise ValueError("Use a title up to 120 characters, a note up to 3,000 characters and context up to 1,000 characters.")
        if kind not in {"experience", "constraint", "preference", "question"} or status not in {"active", "archived"}:
            raise ValueError("Unknown researcher note category or status.")
        with self.connect(True) as db:
            self.require(db, "threads", thread_id)
            if related_item_id:
                self.require(db, "research_items", related_item_id, thread_id)
            old = self.require(db, "researcher_notes", note_id, thread_id) if note_id else None
            if old and old["version"] != version:
                raise Conflict("This note has a newer version. Your draft is preserved; review the latest saved note before replacing it.")
            fields = {"title": title, "kind": kind, "text": text, "basis": basis, "related_item_id": related_item_id or None, "status": status}
            if old and all(old[k] == v for k, v in fields.items()):
                return old
            if status == "active" and (not old or old["status"] != "active"):
                count = db.execute("SELECT COUNT(*) FROM researcher_notes WHERE thread_id=? AND status='active'", (thread_id,)).fetchone()[0]
                if count >= 40:
                    raise ValueError("This research has 40 active notes. Archive an outdated note before adding another.")
            stamp = now()
            ident, next_version = (note_id, old["version"] + 1) if old else (uid("note"), 1)
            if old:
                db.execute("UPDATE researcher_notes SET title=?,kind=?,text=?,basis=?,related_item_id=?,status=?,version=?,updated=? WHERE id=?",
                           (title, kind, text, basis, related_item_id or None, status, next_version, stamp, ident))
            else:
                db.execute("INSERT INTO researcher_notes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                           (ident, thread_id, title, kind, text, basis, related_item_id or None, status, next_version, stamp, stamp))
            row = self.require(db, "researcher_notes", ident, thread_id)
            db.execute("INSERT INTO researcher_note_versions VALUES(?,?,?,?)", (ident, next_version, encode(row), stamp))
            # Stop stale reasoning before it can publish an analysis based on the old context.
            cancelled = self._cancel(db, thread_id, "Your lab context changed. Continue with the updated researcher notes.")
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (stamp, thread_id))
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
            db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            self.event(db, thread_id, "researcher_note.updated", {"id": ident, "version": next_version, "status": status})
            return {**row, "cancelled_task_ids": cancelled}

    def researcher_note_versions(self, thread_id, note_id):
        with self.connect() as db:
            self.require(db, "researcher_notes", note_id, thread_id)
            return [json.loads(r[0]) for r in db.execute("SELECT payload FROM researcher_note_versions WHERE note_id=? ORDER BY version DESC", (note_id,))]

    def record_decision(self, thread_id, title, answer, client_id, base_revision,
                        rationale="", would_change_mind="", source_message_id=None, supersedes_id=None):
        """An explicit browser action by the researcher, never an agent inference.

        Revisions create a new immutable decision and withdraw the previous one.
        The idempotency record is committed with the decision, including on retries.
        """
        title, answer = title.strip(), answer.strip()
        rationale, would_change_mind = rationale.strip(), would_change_mind.strip()
        if not title or len(title) > 140 or not answer or len(answer) > 3000:
            raise ValueError("Use a title up to 140 characters and a decision up to 3,000 characters.")
        if len(rationale) > 1500 or len(would_change_mind) > 1000 or not 8 <= len(client_id) <= 100:
            raise ValueError("Decision reasoning or request identifier exceeds the supported length.")
        request = encode({"title": title, "answer": answer, "rationale": rationale,
                          "would_change_mind": would_change_mind, "source_message_id": source_message_id,
                          "supersedes_id": supersedes_id, "base_revision": base_revision})
        with self.connect(True) as db:
            thread = self.require(db, "threads", thread_id)
            previous = db.execute("SELECT * FROM decision_requests WHERE thread_id=? AND client_id=?", (thread_id, client_id)).fetchone()
            if previous:
                if previous["request"] != request:
                    raise Conflict("This save already has a different result. Review your saved decisions before trying again.")
                row = self.require(db, "decisions", previous["decision_id"], thread_id)
                return {**row, "payload": json.loads(row["payload"]), "replayed": True, "cancelled_task_ids": []}
            if thread["revision"] != base_revision:
                raise Conflict("The research changed while you were editing. Your draft is preserved; review the current choices before saving.")
            old = self.require(db, "decisions", supersedes_id, thread_id) if supersedes_id else None
            if old and old["revoked"]:
                raise Conflict("This decision has already been revised or withdrawn. Review the current choices first.")
            payload = {"action": "researcher_recorded", "answer": answer, "rationale": rationale,
                       "would_change_mind": would_change_mind, "author": "researcher"}
            if source_message_id:
                message = db.execute("SELECT * FROM messages WHERE id=? AND thread_id=? AND role='user'", (source_message_id, thread_id)).fetchone()
                if not message:
                    raise KeyError("Researcher message not found")
                if " ".join(answer.split()) not in " ".join(message["text"].split()):
                    raise ValueError("A decision linked to a message must quote your actual words. Use an exact excerpt or record it as a new statement.")
                payload.update({"source_message_id": source_message_id, "source_message_seq": message["seq"], "source_quote": answer})
                # Protect against recording the same answer twice from separate tabs.
                for existing in db.execute("SELECT id,payload FROM decisions WHERE thread_id=? AND revoked=0", (thread_id,)):
                    data = json.loads(existing["payload"])
                    if data.get("question_id") and data.get("record_kind") != "scientific_choice":
                        continue  # An old question answer is not an explicit adoption.
                    same_origin = data.get("source_message_id") == source_message_id or (not data.get("source_message_id") and data.get("question_id"))
                    if existing["id"] != supersedes_id and same_origin and " ".join(str(data.get("answer", "")).split()) == " ".join(answer.split()):
                        raise Conflict("These words are already recorded as an active decision. Open that decision to revise it.")
            if old:
                payload["supersedes_id"] = old["id"]
                db.execute("UPDATE decisions SET revoked=1 WHERE id=?", (old["id"],))
            ident, stamp = uid("decision"), now()
            db.execute("INSERT INTO decisions(id,thread_id,title,payload,created) VALUES(?,?,?,?,?)", (ident, thread_id, title, encode(payload), stamp))
            db.execute("INSERT INTO decision_requests VALUES(?,?,?,?)", (thread_id, client_id, request, ident))
            cancelled = self._cancel(db, thread_id, "Your decision changed. Continue with the updated researcher choices.")
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (stamp, thread_id))
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
            db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            self.event(db, thread_id, "decision.recorded", {"id": ident, "title": title, "supersedes_id": supersedes_id})
            return {**self.require(db, "decisions", ident, thread_id), "payload": payload, "cancelled_task_ids": cancelled}

    @staticmethod
    def _construct_decision_review(db, thread_id, payload):
        """Live provenance; never rewrite the scientific record to hide an old choice."""
        concept = payload.get("expression_concept") or {}
        decision_id = concept.get("decision_id")
        if not decision_id:
            message_id = concept.get("source_message_id")
            if message_id:
                message = db.execute("SELECT id FROM messages WHERE id=? AND thread_id=? AND role='user'", (message_id, thread_id)).fetchone()
                withdrawn = any(json.loads(d["payload"]).get("source_message_id") == message_id for d in
                                db.execute("SELECT payload FROM decisions WHERE thread_id=? AND revoked=1", (thread_id,)))
                return {"status": "current" if message and not withdrawn else "needs_review", "decision_id": None,
                        "source_message_id": message_id,
                        "message": "Choice traced to the researcher's conversation; biological performance remains unverified." if message and not withdrawn else
                                   "The original conversation choice was withdrawn or is unavailable. Revisit this concept."}
            return {"status": "unlinked", "decision_id": None, "message": "This preview has no linked expression decision."}
        row = db.execute("SELECT revoked,title FROM decisions WHERE id=? AND thread_id=?", (decision_id, thread_id)).fetchone()
        replacement = next((r["id"] for r in db.execute("SELECT id,payload FROM decisions WHERE thread_id=? AND revoked=0", (thread_id,))
                            if json.loads(r["payload"]).get("supersedes_id") == decision_id), None)
        return {"status": "current" if row and not row["revoked"] else "needs_review", "decision_id": decision_id,
                "replacement_id": replacement, "decision_title": row["title"] if row else "Missing researcher decision",
                "message": "Linked researcher choice is current; biological performance remains unverified." if row and not row["revoked"] else
                           "The expression choice behind this review was revised or withdrawn. Revisit the construct before using it in the current design."}

    def submit(self, thread_id: str, text: str, client_id: str, attachment_ids: list[str],
               question_id: str | None = None, *, model: str = "", reasoning_effort: str | None = None,
               approved_deliverables: list[str] | None = None, reply_to: str | None = None,
               reply_choice: str = ""):
        with self.connect(True) as db:
            thread = self.require(db, "threads", thread_id)
            previous = db.execute("SELECT * FROM tasks WHERE thread_id=? AND client_id=?", (thread_id, client_id)).fetchone()
            if previous:
                return dict(previous), False
            # A conversational reply never consumes a formal question or approval.
            linked = None
            if reply_to is not None:
                prompt = latest_prompt(db, thread_id)
                if (not prompt or prompt["message_id"] != reply_to or question_id is not None
                        or approved_deliverables is not None):
                    raise Conflict("This reply is no longer current. Check the latest message.")
                if reply_choice:
                    if (reply_choice not in {o["label"] for o in prompt.get("options", [])}
                            or not (text == reply_choice or text.startswith(reply_choice + "\n\n"))):
                        raise Conflict("This option does not match the original message.")
                elif not text.strip() or bare_continuation(text):
                    raise Conflict("请在卡片中填写回答，或使用下方对话框。"
                                   if re.search(r"[一-龥]", text) else
                                   "Enter an answer on the card or use the chat box below.")
                linked = {"message_id": reply_to, "topic": prompt["topic"], "question": prompt["question"],
                          "choice": reply_choice, "option_key": option_key(prompt)}
            elif reply_choice:
                raise Conflict("A choice needs its original message.")
            # Check under the same write lock as cancellation and supersession.
            # A navigation word is neither an answer nor a change of direction.
            if not question_id and bare_continuation(text) and db.execute("""
                SELECT 1 FROM questions WHERE thread_id=? AND status='pending'
                UNION ALL SELECT 1 FROM proposals WHERE thread_id=? AND status='pending'
                LIMIT 1
            """, (thread_id, thread_id)).fetchone():
                raise Conflict("还有待确认的问题或建议。请先回答，或明确说明想改变的方向。"
                               if re.search(r"[一-龥]", text) else
                               "A question or proposal is still open. Respond to it or describe a change of direction.")
            self._check_usage(db, thread_id)
            message_id = uid("msg")
            if question_id:
                question = self.require(db, "questions", question_id, thread_id)
                if question["status"] != "pending":
                    raise Conflict("This question is no longer pending. Continue in the conversation.")
                payload=json.loads(question["payload"])
                payload["source_message_id"]=message_id
                # What they approved, beside what was proposed, never instead of it. The
                # established approval contract has three decisions and not two -- approve,
                # edit, reject -- and only the first two existed here: a design brief could be
                # taken whole or argued with in prose. A researcher who asked for candidates
                # and an evaluation was shown a brief that also promised a formulation, and
                # approved it without noticing, because the list was something to read rather
                # than something to change. The proposal stays on the record; this is what
                # they actually said yes to, and it is what the approved scope reads.
                brief=payload.get("design_brief")
                if approved_deliverables is not None and isinstance(brief, dict):
                    proposed=[d for d in (brief.get("deliverables") or [])]
                    payload["approved_deliverables"]=[d for d in proposed if d in set(approved_deliverables)]
                db.execute("UPDATE questions SET status='answered',response=?,payload=?,updated=? WHERE id=?", (text,encode(payload),now(),question_id))
                # Only an unmodified concrete decision option establishes adoption.
                # Free text (including refusal or a changed scope) remains an answer.
                if payload.get("question_kind") == "decision" and text in [o.get("label") for o in payload.get("options",[])]:
                    db.execute("INSERT INTO decisions(id,thread_id,title,payload,created) VALUES(?,?,?,?,?)", (uid("decision"),thread_id,text,encode({"action":"user_choice","record_kind":"scientific_choice","question_id":question_id,"question":question["title"],"proposal_context":payload.get("decision_context",""),"answer":text,"source_message_id":message_id}),now()))
                    db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            # A new direction invalidates unanswered options without interpreting it as consent.
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (now(),thread_id))
            for ident in attachment_ids:
                self.require(db, "attachments", ident, thread_id)
            self._cancel(db, thread_id, "New direction received. Continuing with your latest request.")
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
            task_id, stamp = uid("task"), now()
            db.execute("INSERT INTO tasks(id,thread_id,client_id,status,created,updated,model,reasoning_effort) VALUES(?,?,?,?,?,?,?,?)", (task_id, thread_id, client_id, "queued", stamp, stamp, model, reasoning_effort))
            db.execute("INSERT INTO messages(id,thread_id,task_id,role,text,status,attachment_ids,created) VALUES(?,?,?,?,?,?,?,?)", (message_id,thread_id,task_id,"user",text,"completed",encode(attachment_ids),stamp))
            if linked:
                self.event(db, thread_id, "discussion.answered",
                           {**linked, "response_message_id": message_id}, task_id)
            if thread["title"] == "New research":
                db.execute("UPDATE threads SET title=? WHERE id=?", (text[:56] or "File research",thread_id))
            self.event(db, thread_id, "task.queued", {"task_id":task_id}, task_id)
            return self.require(db, "tasks", task_id), True

    def note_answering_models(self, task_id: str, models: list[str]) -> None:
        """Which models actually produced this turn's content, first use first.

        `model` on the same row is what the researcher asked for. They differ whenever a
        saturated upstream pool sends the call to the next allowed model, and on a
        workbench the label under a message is provenance: it has to name the model that
        wrote the text, not the one that was unavailable.
        """
        with self.connect() as db:
            db.execute("UPDATE tasks SET answered_by=? WHERE id=?", (",".join(models), task_id))

    def retry(self, thread_id: str, failed_task_id: str, client_id: str, *, model: str | None = None, reasoning_effort: str | None = None):
        """Resume saved work without duplicating the researcher's message or files."""
        with self.connect(True) as db:
            self.require(db,"threads",thread_id)
            previous=db.execute("SELECT * FROM tasks WHERE thread_id=? AND client_id=?",(thread_id,client_id)).fetchone()
            if previous:
                return dict(previous),False
            self._check_usage(db, thread_id)
            failed=self.require(db,"tasks",failed_task_id,thread_id)
            latest=db.execute("SELECT id FROM tasks WHERE thread_id=? ORDER BY created DESC,rowid DESC LIMIT 1",(thread_id,)).fetchone()
            if failed["status"] not in RESUMABLE or latest["id"]!=failed_task_id:
                raise Conflict("This response has already been resumed or the research direction has changed. Open the latest conversation to continue.")
            task_id,stamp=uid("task"),now()
            db.execute("INSERT INTO tasks(id,thread_id,client_id,status,created,updated,model,reasoning_effort) VALUES(?,?,?,?,?,?,?,?)",(task_id,thread_id,client_id,"queued",stamp,stamp,failed["model"] if model is None else model, failed["reasoning_effort"] if reasoning_effort is None else reasoning_effort))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?",(thread_id,))
            self.event(db,thread_id,"task.queued",{"task_id":task_id,"resumes_task_id":failed_task_id},task_id)
            return self.require(db,"tasks",task_id),True

    @staticmethod
    def _retry_links(db, thread_id: str) -> dict[str, str]:
        # Read only queue links, regardless of how many progress events the turn
        # produced. An interrupted retry may have no scope or messages of its own.
        return {row["task_id"]: row["parent"] for row in db.execute("""
            SELECT e.task_id, p.id AS parent, p.status
            FROM events e JOIN tasks p ON p.thread_id=e.thread_id
                AND p.id=json_extract(e.data,'$.resumes_task_id')
            WHERE e.thread_id=? AND e.kind='task.queued' ORDER BY e.seq
        """, (thread_id,)) if row["status"] in RESUMABLE}

    @classmethod
    def _retry_ancestors(cls, db, thread_id: str, task_id: str) -> list[str]:
        links = cls._retry_links(db, thread_id)
        ancestors = []
        seen = {task_id}
        while (parent := links.get(task_id)) and parent not in seen:
            ancestors.append(parent)
            seen.add(parent)
            task_id = parent
        return ancestors

    def retry_ancestors(self, thread_id: str, task_id: str) -> list[str]:
        """Return the explicit Retry chain in this thread, nearest parent first."""
        with self.connect() as db:
            self.require(db, "tasks", task_id, thread_id)
            return self._retry_ancestors(db, thread_id, task_id)

    def _daily_turn_limit(self):
        limit = int(os.getenv("AMPILOT_DAILY_TURNS", "30"))
        # Zero disables only the daily turn cap; other account limits still apply.
        return max(1, limit) if self.limited and limit != 0 else None

    def usage(self):
        with self.connect() as db:
            used = db.execute("SELECT COUNT(*) FROM tasks WHERE created>=?", (now()[:10],)).fetchone()[0]
        return {"used": used, "daily_limit": self._daily_turn_limit(), "resets": "00:00 UTC"}

    def _check_usage(self, db, thread_id):
        if not self.limited:
            return
        used = db.execute("SELECT COUNT(*) FROM tasks WHERE created>=?", (now()[:10],)).fetchone()[0]
        daily_limit = self._daily_turn_limit()
        if daily_limit is not None and used >= daily_limit:
            raise UsageLimit("Today's research-turn allowance is used. Saved research remains available. It resets at 00:00 UTC.")
        active = db.execute("SELECT COUNT(*) FROM tasks WHERE thread_id!=? AND status IN ('queued','running')", (thread_id,)).fetchone()[0]
        if active >= 2:
            raise UsageLimit("Two of your conversations are already working. Stop one or wait for it to finish.")

    def save_item(self, thread_id, task_id, kind, title, summary, payload, item_id=None, version=None):
        if kind not in {"plan", "evaluation", "formulation", "construct", "figure", "generation", "reference"}:
            raise ValueError("Unknown research material type")
        with self.connect(True) as db:
            self.require(db,"threads",thread_id)
            if self.require(db,"tasks",task_id,thread_id)["status"] != "running":
                raise Conflict("Task stopped")
            stamp=now()
            if item_id:
                old=self.require(db,"research_items",item_id,thread_id)
                if old["kind"] != kind or old["version"] != version:
                    raise Conflict(f"This material changed. Read {item_id} at current version {old['version']} before updating.")
                version+=1
                db.execute("UPDATE research_items SET title=?,summary=?,payload=?,version=?,task_id=?,updated=? WHERE id=?", (title,summary,encode(payload),version,task_id,stamp,item_id))
            else:
                item_id,version=uid("research"),1
                db.execute("INSERT INTO research_items VALUES(?,?,?,?,?,?,?,?,?,?)", (item_id,thread_id,kind,title,summary,encode(payload),version,task_id,stamp,stamp))
            db.execute("INSERT INTO research_item_versions VALUES(?,?,?,?)",(item_id,version,encode(payload),stamp))
            self.event(db,thread_id,"research.updated",{"id":item_id,"kind":kind,"title":title,"version":version},task_id)
            return {"id":item_id,"kind":kind,"title":title,"summary":summary,"version":version}

    def item(self, thread_id, item_id, version=None):
        with self.connect() as db:
            db.execute("BEGIN")
            row=self.require(db,"research_items",item_id,thread_id)
            row["research_revision"] = self.require(db, "threads", thread_id)["revision"]
            row["current_version"] = row["version"]
            if version is not None:
                historic = db.execute("SELECT * FROM research_item_versions WHERE item_id=? AND version=?", (item_id, version)).fetchone()
                if not historic:
                    raise KeyError("Research version not found")
                row.update({"payload": historic["payload"], "version": historic["version"], "updated": historic["created"]})
            row["payload"]=json.loads(row["payload"])
            if row["kind"] == "construct":
                row["decision_review"] = self._construct_decision_review(db, thread_id, row["payload"])
            return row

    @staticmethod
    def _document_sequence_versions(db, thread_id, content):
        """Resolve legacy links only through a unique saved main-map identity.

        Timestamps, a reused protein-concept figure, or the current construct
        version cannot establish which DNA review a report actually contains.
        """
        import re
        figures = set(re.findall(r'!\[[^\]]*\]\(figure:(research_[a-f0-9]{20})\)', content))
        targets = set(re.findall(r'\]\(/#sequence/' + re.escape(thread_id) + r'/(research_[a-f0-9]{20})\)', content))
        resolved = {}
        for item_id in targets:
            matches = []
            for row in db.execute("SELECT v.version,v.payload FROM research_item_versions v JOIN research_items i ON i.id=v.item_id WHERE i.thread_id=? AND i.kind='construct' AND i.id=?", (thread_id, item_id)):
                figure_id = json.loads(row["payload"]).get("figure_id")
                if figure_id in figures:
                    matches.append({"version": row["version"], "figure_id": figure_id})
            if len(matches) == 1:
                resolved[item_id] = matches[0]
        return resolved

    def construct_sequence_history(self, thread_id, item_id):
        with self.connect() as db:
            item = self.require(db, "research_items", item_id, thread_id)
            if item["kind"] != "construct":
                raise ValueError("Sequence history belongs to a construct review.")
            versions = []
            for row in db.execute("SELECT * FROM research_item_versions WHERE item_id=? ORDER BY version DESC", (item_id,)):
                payload = json.loads(row["payload"])
                record = payload.get("sequence_record") or {}
                versions.append({"version": row["version"], "created": row["created"],
                    "sequence_link": payload.get("sequence_link"), "figure_id": payload.get("figure_id"),
                    "filename": record.get("filename"), "attachment_id": record.get("attachment_id"),
                    "record_id": record.get("record_id"), "length_bp": record.get("length_bp"),
                    "sequence_sha256": record.get("sequence_sha256"),
                    "decision_review": self._construct_decision_review(db, thread_id, payload)})
            return {"item_id": item_id, "current_version": item["version"], "versions": versions}

    @staticmethod
    def _research_edit_replay(db, thread_id, client_id, request):
        old = db.execute("SELECT * FROM research_edit_requests WHERE thread_id=? AND client_id=?", (thread_id, client_id)).fetchone()
        if not old:
            return None
        if old["request"] != request:
            raise Conflict("This save identifier already refers to another edit. Reload the current construct before saving a different change.")
        return {**json.loads(old["response"]), "replayed": True, "cancelled_task_ids": []}

    def research_edit_replay(self, thread_id, client_id, request):
        with self.connect() as db:
            self.require(db, "threads", thread_id)
            return self._research_edit_replay(db, thread_id, client_id, request)

    def save_construct_sequence(self, thread_id, item_id, version, base_revision, client_id, request, payload, figures, expected_files):
        """Commit reviewed file provenance, new immutable figures and version together.

        Only the local researcher endpoint supplies the prepared payload. User
        and agent inputs cannot submit arbitrary figure bytes through that API.
        """
        import hashlib
        with self.connect(True) as db:
            replay = self._research_edit_replay(db, thread_id, client_id, request)
            if replay:
                return replay
            thread = self.require(db, "threads", thread_id)
            old = self.require(db, "research_items", item_id, thread_id)
            if old["kind"] != "construct":
                raise ValueError("Only construct reviews can have a sequence link.")
            if old["version"] != version or thread["revision"] != base_revision:
                raise Conflict("The construct or research context changed. Your draft is preserved; reload the current review before saving.")
            # Validate the exact source bytes again at commit, including pinned
            # candidate inputs, so preparation cannot publish a changed file.
            for attachment_id, expected in expected_files.items():
                attachment = self.require(db, "attachments", attachment_id, thread_id)
                path = Path(attachment["path"])
                if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    raise Conflict("An original input file changed during review. Re-import it before linking the sequence.")
            stamp, next_version = now(), version + 1
            for figure in figures:
                db.execute("INSERT INTO research_items VALUES(?,?,?,?,?,?,?,?,?,?)", (figure["id"], thread_id, "figure", figure["title"], figure["summary"], encode(figure["payload"]), 1, None, stamp, stamp))
                db.execute("INSERT INTO research_item_versions VALUES(?,?,?,?)", (figure["id"], 1, encode(figure["payload"]), stamp))
            db.execute("UPDATE research_items SET payload=?,summary=?,version=?,updated=? WHERE id=?", (encode(payload), "Researcher-linked sequence review" if payload.get("sequence_record") else "Sequence link removed; expression concept retained", next_version, stamp, item_id))
            db.execute("INSERT INTO research_item_versions VALUES(?,?,?,?)", (item_id, next_version, encode(payload), stamp))
            cancelled = self._cancel(db, thread_id, "The construct sequence link changed. Continue with the current saved review.")
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (stamp, thread_id))
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
            db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            response = {"id": item_id, "version": next_version, "figure_id": payload.get("figure_id"),
                        "sequence_link": payload.get("sequence_link"), "build_ready": False,
                        "interactive_view_url": f"/#sequence/{thread_id}/{item_id}?version={next_version}"}
            db.execute("INSERT INTO research_edit_requests VALUES(?,?,?,?,?)", (thread_id, client_id, request, encode(response), stamp))
            self.event(db, thread_id, "research.updated", {"id": item_id, "kind": "construct", "title": old["title"], "version": next_version, "author": "researcher"})
            return {**response, "cancelled_task_ids": cancelled}

    def ask_question(self, thread_id, task_id, title, why, options, decision_context="", question_kind="clarification", *, input_id=None, recommendation="", design_brief=None, execution_step=None):
        with self.connect(True) as db:
            if self.require(db,"tasks",task_id,thread_id)["status"] != "running":
                raise Conflict("Task stopped")
            if db.execute("SELECT 1 FROM questions WHERE thread_id=? AND status='pending'",(thread_id,)).fetchone():
                raise Conflict("A question is already waiting for the researcher.")
            ident,stamp=uid("question"),now()
            payload={"why":why,"options":options,"decision_context":decision_context,"question_kind":question_kind,"input_id":input_id,"recommendation":recommendation,"design_brief":design_brief}
            if isinstance(design_brief, dict):
                # Old cards used the default clarification kind even for real
                # approvals. Mark new intent explicitly rather than reinterpret
                # historical answers and silently discard their approved scope.
                payload["design_brief_role"] = "provisional" if question_kind == "clarification" else "approval"
            if execution_step is not None:
                payload["execution_step"] = execution_step
            db.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?)",(ident,thread_id,task_id,title,encode(payload),"pending","",stamp,stamp))
            self.event(db,thread_id,"question.created",{"id":ident},task_id)
            return {"id":ident,"awaiting_user":True,"title":title,**payload}

    def _cancel(self, db, thread_id: str, reason: str):
        ids = [r[0] for r in db.execute("SELECT id FROM tasks WHERE thread_id=? AND status IN ('queued','running')", (thread_id,))]
        for ident in ids:
            db.execute("UPDATE tasks SET status='cancelled',updated=? WHERE id=?", (now(),ident))
            db.execute("UPDATE messages SET status='cancelled' WHERE task_id=? AND role='assistant' AND status='streaming'", (ident,))
            db.execute("UPDATE proposals SET status='superseded' WHERE task_id=? AND status='pending'", (ident,))
            self.event(db,thread_id,"task.cancelled",{"reason":reason},ident)
        return ids

    def cancel(self, thread_id: str):
        with self.connect(True) as db:
            self.require(db,"threads",thread_id)
            return self._cancel(db,thread_id,"Stopped. You can continue refining the question.")

    def active(self, task_id: str) -> bool:
        with self.connect() as db:
            row = db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
            return bool(row and row[0] in {"queued","running"})

    def start(self, task_id: str):
        with self.connect(True) as db:
            row = self.require(db,"tasks",task_id,include_deleted=True)
            if row["status"] != "queued":
                return False
            db.execute("UPDATE tasks SET status='running',updated=? WHERE id=?", (now(),task_id))
            self.event(db,row["thread_id"],"task.started",{},task_id)
            return True

    def recover(self):
        with self.connect(True) as db:
            for row in db.execute("SELECT id,thread_id FROM tasks WHERE status IN ('queued','running')").fetchall():
                db.execute("UPDATE tasks SET status='interrupted',error=?,updated=? WHERE id=?", ("The service restarted. Your work is saved; you can retry.",now(),row["id"]))
                db.execute("UPDATE messages SET status='interrupted' WHERE task_id=? AND status='streaming'", (row["id"],))
                db.execute("UPDATE proposals SET status='superseded' WHERE task_id=? AND status='pending'", (row["id"],))
                self.event(db,row["thread_id"],"task.interrupted",{},row["id"])

    def emit(self, thread_id: str, task_id: str, kind: str, data: dict):
        with self.connect(True) as db:
            if self.require(db,"tasks",task_id,thread_id,include_deleted=True)["status"] not in {"queued","running"}:
                return False
            self.event(db,thread_id,kind,data,task_id)
            return True

    def record_after_the_turn(self, thread_id: str, task_id: str, kind: str, data: dict):
        """Write an event about a turn that has already ended.

        emit() refuses once the task is no longer running, which is right for progress -- a
        stopped turn should not go on narrating. This is for the opposite case: something the
        server works out about the turn after it finished, which by definition arrives too
        late for emit. The trajectory check is the one that needs it.
        """
        with self.connect(True) as db:
            self.require(db, "tasks", task_id, thread_id, include_deleted=True)
            self.event(db, thread_id, kind, data, task_id)
            return True

    def answer(self, thread_id: str, task_id: str, text: str, status: str = "streaming"):
        with self.connect(True) as db:
            if self.require(db,"tasks",task_id,thread_id,include_deleted=True)["status"] not in {"queued","running"}:
                return False
            old = db.execute("SELECT id FROM messages WHERE task_id=? AND role='assistant'", (task_id,)).fetchone()
            if old:
                db.execute("UPDATE messages SET text=?,status=? WHERE id=?", (text,status,old[0]))
            else:
                db.execute("INSERT INTO messages(id,thread_id,task_id,role,text,status,created) VALUES(?,?,?,?,?,?,?)", (uid("msg"),thread_id,task_id,"assistant",text,status,now()))
            self.event(db,thread_id,"answer.updated",{"text":text,"status":status},task_id)
            return True

    def finish(self, thread_id: str, task_id: str, status: str = "completed", error: str = ""):
        with self.connect(True) as db:
            if self.require(db,"tasks",task_id,thread_id,include_deleted=True)["status"] not in {"queued","running"}:
                return
            if status == "waiting":
                # The question is saved before its scientific context is reviewed.
                # Keep the context used by later decisions equal to what was actually
                # published, rather than retaining the rejected provisional claims.
                answer = db.execute("SELECT text FROM messages WHERE task_id=? AND role='assistant'", (task_id,)).fetchone()
                for question in db.execute("SELECT id,payload FROM questions WHERE thread_id=? AND task_id=? AND status='pending'", (thread_id,task_id)).fetchall():
                    payload = json.loads(question["payload"])
                    context = answer["text"] if answer else ""
                    if payload.get("decision_context", "") != context:
                        payload["decision_context"] = context
                        db.execute("UPDATE questions SET payload=?,updated=? WHERE id=?", (encode(payload),now(),question["id"]))
                        self.event(db,thread_id,"question.updated",{"id":question["id"]},task_id)
            db.execute("UPDATE tasks SET status=?,error=?,updated=? WHERE id=?", (status,error,now(),task_id))
            db.execute("UPDATE messages SET status=? WHERE task_id=? AND role='assistant'", (status,task_id))
            self.event(db,thread_id,"task."+status,{"error":error},task_id)

    def events(self, thread_id: str, after: int = 0, limit: int = 100, kind: str | None = None):
        """Recent events, or -- with `kind` -- every event of one kind.

        A caller asking "has this ever happened" cannot use a window: a window of the most
        recent events of every kind is how a completed stage silently un-completed once a
        conversation outgrew it, and the same window over milestones would emit a second copy
        of a card that had already been shown. One kind is a small fraction of the log, so it
        is returned whole.
        """
        with self.connect() as db:
            self.require(db, "threads", thread_id)
            if kind:
                rows = db.execute("SELECT * FROM events WHERE thread_id=? AND seq>? AND kind=? ORDER BY seq",
                                  (thread_id, after, kind))
            else:
                rows = db.execute("SELECT * FROM events WHERE thread_id=? AND seq>? ORDER BY seq LIMIT ?",
                                  (thread_id, after, min(limit, 500)))
            return [{**dict(r), "data": json.loads(r["data"])} for r in rows]

    def save_sources(self, thread_id: str, sources: list[dict], task_id: str | None = None):
        with self.connect(True) as db:
            self.require(db, "threads", thread_id)
            if task_id and self.require(db,"tasks",task_id,thread_id)["status"] != "running":
                raise Conflict("Task stopped")
            for source in sources:
                previous = db.execute("SELECT payload FROM sources WHERE thread_id=? AND id=?", (thread_id, source["id"])).fetchone()
                saved = merge_source_evidence(json.loads(previous[0]) if previous else {}, source)
                db.execute("INSERT OR REPLACE INTO sources(id,thread_id,payload) VALUES(?,?,?)", (saved["id"],thread_id,encode(saved)))
                if saved.get("collection")=="online_literature":
                    previous=db.execute("SELECT payload FROM research_library WHERE id=?",(source["id"],)).fetchone()
                    old=json.loads(previous[0]) if previous else {}
                    library_source = merge_source_evidence(old, saved)
                    db.execute("INSERT OR REPLACE INTO research_library VALUES(?,?,?)",(source["id"],encode(library_source),now()))
                    db.execute("DELETE FROM research_library_fts WHERE id=?",(source["id"],))
                    db.execute("INSERT INTO research_library_fts VALUES(?,?,?)",(source["id"],library_source.get("title",""),library_source.get("excerpt","")))
            self.event(db,thread_id,"sources.updated",{"count":len(sources)},task_id)

    def search_library(self,query,limit=8):
        tokens=re.findall(r"[\w-]+",query.lower())[:20]
        terms=[t for t in tokens if len(t)>2 and t not in {"the","and","for","with","from","that","this"}]
        if not terms:
            return []
        expression=" OR ".join('"'+t.replace('"','""')+'"' for t in terms)
        with self.connect() as db:
            rows=db.execute("SELECT l.payload FROM research_library_fts f JOIN research_library l ON l.id=f.id WHERE research_library_fts MATCH ? ORDER BY bm25(research_library_fts,0,3,1) LIMIT ?",(expression,max(1,min(limit,12))))
            return [json.loads(r[0]) for r in rows]

    @staticmethod
    def _artifact_with_review(db, thread_id, doc):
        from runtime.studio_document_review import document_review
        doc["review"] = document_review(db, thread_id, doc)
        doc["stale"] = int(bool(doc["stale"]) or doc["review"]["status"] in {"context_changed", "legacy_unknown"})
        return doc

    def _replayed_artifact(self, db, thread_id, task_id, artifact_id, kind, title, content):
        # artifact.updated commits with the version, even if a restart prevents
        # the later document.delivery receipt. Only the exact current version
        # from this request can be reused. A new message can request a copy.
        lineage = {task_id, *self._retry_ancestors(db, thread_id, task_id)}
        matches = db.execute("""
            SELECT a.id, a.version, e.task_id
            FROM events e JOIN artifacts a ON a.thread_id=e.thread_id
                AND a.id=json_extract(e.data,'$.id') AND a.version=json_extract(e.data,'$.version')
            WHERE e.thread_id=? AND e.kind='artifact.updated' AND json_extract(e.data,'$.author')='agent'
                AND a.kind=? AND a.title=? AND a.content=?
                AND (a.id=? OR (? IS NULL AND a.version=1))
            ORDER BY e.seq DESC
        """, (thread_id, kind, title, content, artifact_id, artifact_id))
        match = next((row for row in matches if row["task_id"] in lineage), None)
        if not match:
            return None
        doc = self._artifact_with_review(db, thread_id, self.require(db, "artifacts", match["id"], thread_id))
        doc["replayed"] = True
        if doc["stale"] or db.execute("""
            SELECT 1 FROM events WHERE thread_id=? AND kind='document.delivery'
                AND json_extract(data,'$.artifact_id')=? AND json_extract(data,'$.version')=?
                AND json_extract(data,'$.status')='review_required' LIMIT 1
        """, (thread_id, doc["id"], doc["version"])).fetchone():
            doc["requires_review"] = True
        self.event(db, thread_id, "artifact.reused",
                   {"id": doc["id"], "version": doc["version"], "original_task_id": match["task_id"]}, task_id)
        return doc

    def save_artifact(self, thread_id: str, title: str, content: str, kind: str = "document", artifact_id: str | None = None, version: int | None = None, author: str = "user", task_id: str | None = None):
        if len(content) > 150000:
            raise ValueError("The document is too long. Split it before saving.")
        with self.connect(True) as db:
            self.require(db,"threads",thread_id)
            if task_id and self.require(db,"tasks",task_id,thread_id)["status"] != "running":
                raise Conflict("Task stopped")
            if artifact_id:
                old = self.require(db,"artifacts",artifact_id,thread_id)
                if version != old["version"]:
                    raise Conflict("This document has a newer version. Refresh before saving.")
                if author == "agent":
                    restored = self._researcher_removed_figures(db, artifact_id) & self._document_figures(content)
                    if restored:
                        raise Conflict("This update restores figures removed in a researcher edit: " + ", ".join(sorted(restored)) + ". Keep them out and continue the requested update using the current document. A researcher can restore a removed figure in the document editor.")
            if author == "agent" and task_id:
                replay = self._replayed_artifact(db, thread_id, task_id, artifact_id, kind, title, content)
                if replay:
                    return replay
            if artifact_id:
                next_version = old["version"]+1
                # Editing a typo or an agent rewrite is not researcher review.
                db.execute("UPDATE artifacts SET title=?,content=?,version=?,updated=? WHERE id=?", (title,content,next_version,now(),artifact_id))
            else:
                artifact_id,next_version = uid("artifact"),1
                db.execute("INSERT INTO artifacts(id,thread_id,title,kind,content,updated) VALUES(?,?,?,?,?,?)", (artifact_id,thread_id,title,kind,content,now()))
                from runtime.studio_document_review import context_basis
                db.execute("INSERT INTO document_review_baselines VALUES(?,?,?,?)", (artifact_id,next_version,encode(context_basis(db,thread_id,content)),now()))
            db.execute("INSERT INTO artifact_versions(artifact_id,version,content,author,created) VALUES(?,?,?,?,?)", (artifact_id,next_version,content,author,now()))
            self.event(db,thread_id,"artifact.updated",{"id":artifact_id,"version":next_version,"author":author},task_id)
            doc = self.require(db,"artifacts",artifact_id)
            return self._artifact_with_review(db, thread_id, doc)

    def document_review(self, thread_id, artifact_id):
        from runtime.studio_document_review import document_review
        with self.connect() as db:
            db.execute("BEGIN")
            doc = self.require(db,"artifacts",artifact_id,thread_id)
            return document_review(db,thread_id,doc,details=True)

    def record_document_review(self, thread_id, artifact_id, version, context_token, note, client_id):
        """Explicit local researcher action; no agent tool can write this record."""
        from runtime.studio_document_review import context_basis, fingerprint
        if not isinstance(note,str) or not note.strip() or len(note)>2000:
            raise ValueError("Add a review note of up to 2,000 characters, including any open concerns.")
        if not isinstance(client_id,str) or not 8<=len(client_id)<=100:
            raise ValueError("A valid review request ID is required.")
        request = encode({"artifact_id":artifact_id,"version":version,"context_token":context_token,"note":note.strip()})
        with self.connect(True) as db:
            doc = self.require(db,"artifacts",artifact_id,thread_id)
            previous = db.execute("SELECT * FROM document_review_requests WHERE thread_id=? AND client_id=?",(thread_id,client_id)).fetchone()
            if previous:
                if previous["request"] != request:
                    raise Conflict("This retry key belongs to a different review. Reload the comparison before recording another review.")
                row = db.execute("SELECT id,document_version,note,created FROM document_reviews WHERE id=?",(previous["review_id"],)).fetchone()
                return {**dict(row),"replayed":True}
            current = context_basis(db,thread_id,doc["content"])
            if doc["version"] != version or fingerprint(current) != context_token:
                raise Conflict("The document or research changed while you were reviewing. Your note is preserved; reload the comparison before recording your review.")
            ident,stamp = uid("review"),now()
            db.execute("INSERT INTO document_reviews(id,artifact_id,document_version,note,basis,created) VALUES(?,?,?,?,?,?)",(ident,artifact_id,version,note.strip(),encode(current),stamp))
            db.execute("INSERT INTO document_review_requests VALUES(?,?,?,?)",(thread_id,client_id,request,ident))
            db.execute("UPDATE artifacts SET stale=0 WHERE id=?",(artifact_id,))
            self.event(db,thread_id,"document.reviewed",{"id":artifact_id,"version":version,"review_id":ident,"author":"user"})
            return {"id":ident,"document_version":version,"note":note.strip(),"created":stamp,"replayed":False}

    @staticmethod
    def _document_figures(content):
        return set(re.findall(r"(?:figure:|/research/)(research_[a-f0-9]{20})(?:/figure)?", content))

    @classmethod
    def _researcher_removed_figures(cls, db, artifact_id):
        previous, removed = set(), set()
        for row in db.execute("SELECT content,author FROM artifact_versions WHERE artifact_id=? ORDER BY version", (artifact_id,)):
            current = cls._document_figures(row["content"])
            if row["author"] == "user":
                removed.update(previous - current)
                removed.difference_update(current)
            previous = current
        return removed

    def document_edit_constraints(self, thread_id, artifact_id):
        with self.connect() as db:
            self.require(db, "artifacts", artifact_id, thread_id)
            return {"researcher_removed_figure_ids": sorted(self._researcher_removed_figures(db, artifact_id)),
                    "rule": "Use the current document as the editing baseline. Do not reintroduce figures removed by the researcher from older drafts or conversation history. Preserve their other edits and make only the requested changes."}

    def versions(self, thread_id: str, artifact_id: str):
        with self.connect() as db:
            self.require(db,"artifacts",artifact_id,thread_id)
            return [dict(r) for r in db.execute("SELECT * FROM artifact_versions WHERE artifact_id=? ORDER BY version DESC", (artifact_id,))]

    def propose(self, thread_id: str, task_id: str, title: str, action: str, payload: dict):
        with self.connect(True) as db:
            task = self.require(db,"tasks",task_id,thread_id)
            if task["status"] != "running":
                raise Conflict("Task stopped")
            thread = self.require(db,"threads",thread_id)
            ident = uid("proposal")
            db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?)", (ident,thread_id,task_id,title,action,encode(payload),"pending",thread["revision"],now()))
            self.event(db,thread_id,"proposal.created",{"id":ident,"title":title},task_id)
            return {"id":ident,"status":"pending","message":"Suggestion created for review. No confirmed decision was changed."}

    def resolve_proposal(self, thread_id: str, proposal_id: str, accept: bool):
        with self.connect(True) as db:
            p = self.require(db,"proposals",proposal_id,thread_id)
            if p["status"] != "pending":
                return {"id":proposal_id,"status":p["status"]}
            thread = self.require(db,"threads",thread_id)
            if accept and p["base_revision"] != thread["revision"]:
                raise Conflict("Research decisions have changed. Review a fresh proposal.")
            payload = json.loads(p["payload"])
            decision_id = None
            cancelled = []
            if accept:
                cancelled = self._cancel(db,thread_id,"Research decisions changed. Continue with the updated context.")
                db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (now(), thread_id))
                db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending' AND id<>?", (thread_id, proposal_id))
                decision_id = uid("decision")
                db.execute("INSERT INTO decisions(id,thread_id,proposal_id,title,payload,created) VALUES(?,?,?,?,?,?)", (decision_id,thread_id,proposal_id,p["title"],encode({"action":p["action"],**payload}),now()))
                db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
                db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            status = "accepted" if accept else "dismissed"
            db.execute("UPDATE proposals SET status=? WHERE id=?", (status,proposal_id))
            self.event(db,thread_id,"proposal."+status,{"id":proposal_id,"decision_id":decision_id,"title":p["title"]})
            return {"id":proposal_id,"status":status,"decision_id":decision_id,"action":p["action"],"payload":payload,"cancelled_task_ids":cancelled}

    def undo_decision(self, thread_id: str, decision_id: str):
        with self.connect(True) as db:
            row = self.require(db,"decisions",decision_id,thread_id)
            if row["revoked"]:
                return []
            cancelled = self._cancel(db,thread_id,"A decision was undone. Continue with the updated context.")
            db.execute("UPDATE decisions SET revoked=1 WHERE id=?", (decision_id,))
            db.execute("UPDATE questions SET status='superseded',updated=? WHERE thread_id=? AND status='pending'", (now(), thread_id))
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='pending'", (thread_id,))
            db.execute("UPDATE threads SET revision=revision+1 WHERE id=?", (thread_id,))
            db.execute("UPDATE artifacts SET stale=1 WHERE thread_id=?", (thread_id,))
            self.event(db,thread_id,"decision.revoked",{"id":decision_id,"title":row["title"]})
            return cancelled

    def add_attachment(self, thread_id: str, name: str, path: str, payload: dict, attachment_id: str, task_id: str | None = None):
        with self.connect(True) as db:
            self.require(db,"threads",thread_id)
            if task_id and self.require(db,"tasks",task_id,thread_id)["status"] != "running":
                raise Conflict("Task stopped. File was not attached.")
            if self.limited:
                used = db.execute("SELECT COALESCE(SUM(json_extract(payload,'$.bytes')),0) FROM attachments").fetchone()[0]
                if used + payload.get("bytes", 0) > 256 * 1024 * 1024:
                    raise UsageLimit("This account has reached its 256 MB upload allowance. Contact the administrator.")
            db.execute("INSERT INTO attachments VALUES(?,?,?,?,?,?)", (attachment_id,thread_id,name,path,encode(payload),now()))
            self.event(db,thread_id,"attachment.added",{"id":attachment_id,"name":name})

    def attachment(self, thread_id: str, attachment_id: str):
        with self.connect() as db:
            row = self.require(db,"attachments",attachment_id,thread_id)
            row["payload"] = json.loads(row["payload"])
            return row

    def import_measurements(self, thread_id: str, attachment_id: str, rows: list[dict]):
        with self.connect(True) as db:
            self.require(db,"attachments",attachment_id,thread_id)
            count = 0
            for row in rows:
                result = db.execute("INSERT OR IGNORE INTO measurements VALUES(?,?,?,?,?,?)", (uid("measurement"),thread_id,attachment_id,row["row_index"],encode(row),now()))
                count += result.rowcount
            self.event(db,thread_id,"measurements.imported",{"count":count,"attachment_id":attachment_id})
            return count
