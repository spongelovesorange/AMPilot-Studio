"""Local-first conversational workspace API."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse
from typing import Optional, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, ConfigDict, field_validator

from runtime.project_paths import workspace_root as runtime_root
from runtime.model_config import split_endpoint
from runtime import guest
from runtime.access import validate_request, auth_required, accounts, COOKIE
from runtime.studio_store import StudioStore, Conflict, UsageLimit, uid
from studio.reasoning import selected_effort, selectable_efforts
from studio.agent import StudioRunner, model_config, model_connected, permitted_model
from studio.codex import codex_binary
from studio.files import parse_file, validate_measurements, MAX_BYTES
from studio.tools import StudioTools, TOOL_SPECS, MUTATING_TOOLS


class StudioRoute(APIRoute):
    def get_route_handler(self):
        original=super().get_route_handler()
        async def handler(request):
            try:
                return await original(request)
            except Conflict as exc:
                raise HTTPException(409,str(exc)) from exc
            except UsageLimit as exc:
                raise HTTPException(429,str(exc)) from exc
            except KeyError as exc:
                raise HTTPException(404,"Record not found") from exc
            except ValueError as exc:
                raise HTTPException(400,str(exc)[:500]) from exc
        return handler


def local_request(request: Request):
    validate_request(request)


router=APIRouter(prefix="/api/studio",route_class=StudioRoute,dependencies=[Depends(local_request)])


_workspace_lock = threading.RLock()
_stores = {}
_runners = {}


def get_store():
    path = str((runtime_root() / "studio.sqlite").resolve())
    with _workspace_lock:
        if path not in _stores:
            # A browser that was already here before the example existed, or that brought
            # back its own checkpoint, still arrives without it. Adding it beside their
            # research is idempotent and happens once per workspace.
            from runtime import guest
            if guest.enabled():
                guest.seed(Path(path).parent)
            store = StudioStore(path, limited=auth_required())
            store.recover()
            _stores[path] = store
        return _stores[path]


def get_runner():
    store = get_store()
    with _workspace_lock:
        key = str(store.path)
        if key not in _runners:
            _runners[key] = StudioRunner(store)
        return _runners[key]


def permitted_engine(engine):
    if engine not in {"compatible", "codex"}:
        raise ValueError("Unknown runtime")
    if auth_required() and engine != "compatible":
        raise HTTPException(403, "The execution engine is managed by the administrator.")
    return engine


class ProjectInput(BaseModel):
    title: str = Field(min_length=1,max_length=140)
    notes: str = Field(default="",max_length=30000)
    version: Optional[int] = None


class ResearcherNoteInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    kind: str
    text: str = Field(min_length=1, max_length=3000)
    basis: str = Field(default="", max_length=1000)
    related_item_id: Optional[str] = None
    status: str = "active"
    version: Optional[int] = None


class ResearcherDecisionInput(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    answer: str = Field(min_length=1, max_length=3000)
    rationale: str = Field(default="", max_length=1500)
    would_change_mind: str = Field(default="", max_length=1000)
    source_message_id: Optional[str] = None
    supersedes_id: Optional[str] = None
    client_id: str = Field(min_length=8, max_length=100)
    base_revision: int = Field(ge=1)


@router.post("/threads/{thread_id}/decisions")
def record_researcher_decision(thread_id: str, body: ResearcherDecisionInput):
    row = get_store().record_decision(thread_id, **body.model_dump())
    if row.get("cancelled_task_ids"):
        get_runner().cancel_tasks(row["cancelled_task_ids"])
    return row


@router.post("/threads/{thread_id}/researcher-notes")
def add_researcher_note(thread_id: str, body: ResearcherNoteInput):
    row = get_store().save_researcher_note(thread_id, **body.model_dump())
    if row.get("cancelled_task_ids"):
        get_runner().cancel_tasks(row["cancelled_task_ids"])
    return row


@router.put("/threads/{thread_id}/researcher-notes/{note_id}")
def update_researcher_note(thread_id: str, note_id: str, body: ResearcherNoteInput):
    row = get_store().save_researcher_note(thread_id, note_id=note_id, **body.model_dump())
    if row.get("cancelled_task_ids"):
        get_runner().cancel_tasks(row["cancelled_task_ids"])
    return row


@router.get("/threads/{thread_id}/researcher-notes/{note_id}/versions")
def researcher_note_history(thread_id: str, note_id: str):
    return get_store().researcher_note_versions(thread_id, note_id)


class ThreadInput(BaseModel):
    title: str = Field(default="New research",min_length=1,max_length=140)
    project_id: str = "local"


class MessageInput(BaseModel):
    text: str = Field(min_length=1,max_length=30000)
    client_id: str = Field(min_length=8,max_length=100)
    attachment_ids: list[str] = Field(default_factory=list,max_length=20)
    engine: str = "compatible"
    model: Optional[str] = Field(default=None, max_length=200)
    reasoning_effort: Optional[str] = Field(default=None, max_length=20)
    question_id: Optional[str] = None
    reply_to: Optional[str] = Field(default=None, min_length=1, max_length=100)
    reply_choice: str = Field(default="", max_length=180)
    # Which of a design brief's deliverables the researcher kept when they approved it.
    # Omitted means they took the brief as proposed; [] means they kept none of it.
    approved_deliverables: Optional[list[str]] = Field(default=None, max_length=12)


class RetryInput(BaseModel):
    client_id: str = Field(min_length=8,max_length=100)
    engine: str = "compatible"
    model: Optional[str] = Field(default=None, max_length=200)
    reasoning_effort: Optional[str] = Field(default=None, max_length=20)


class DocumentInput(BaseModel):
    title: str = Field(min_length=1,max_length=140)
    content: str = Field(default="",max_length=150000)
    version: Optional[int] = None


@router.get("/status")
def status():
    from amp.literature.semantic_corpus import corpus_status
    config=model_config()
    if auth_required():
        config["engine"] = "compatible"
    connected=any(model_connected(config, spec) for spec in config["allowed_models"])
    unencrypted=sorted({split_endpoint(spec)[1] for spec, routes in (config.get("_source_routes") or {}).items()
                        if spec in config["allowed_models"] and split_endpoint(spec)[1]
                        and any(urlparse(route["base_url"]).scheme == "http" for route in routes)})
    return {"research_corpus":corpus_status(),"name":"AMPilot","version":"0.2.0","connected":connected,"model":config["model"],"models":config["allowed_models"],
        "unencrypted_sources":unencrypted,
        "reasoning_effort":selected_effort(None,config),"reasoning_options":{m:selectable_efforts(m) for m in config["allowed_models"]},
        "default_engine":config["engine"],"codex_available":not auth_required() and bool(codex_binary()),"engine_locked":auth_required(),"provider_host":urlparse(config["base_url"]).hostname,
        "sources_scope":"Local database + PubMed / Europe PMC" if os.getenv("AMPILOT_ONLINE_RESEARCH","1").lower() not in {"0","false","off"} else "Locally indexed sources","tools":len(TOOL_SPECS),"mcp_available":True,
        "components":["Codex app-server","MCP SDK","Vue","CodeMirror","DOMPurify","Pixelarticons"]}


@router.get("/projects")
def projects():
    return get_store().list_projects()


@router.post("/projects")
def create_project(body: ProjectInput):
    return get_store().save_project(body.title,notes=body.notes)


@router.put("/projects/{project_id}")
def update_project(project_id: str,body: ProjectInput):
    return get_store().save_project(body.title,project_id,body.notes,body.version)


@router.get("/threads")
def threads(q: str = "",project_id: str = ""):
    return get_store().list_threads(q,project_id)


@router.post("/threads")
def create_thread(body: ThreadInput):
    return get_store().create_thread(body.title,body.project_id)


@router.get("/usage")
def usage():
    return get_store().usage()


@router.get("/trash")
def trash():
    return get_store().list_trash()


@router.delete("/threads/{thread_id}")
def delete_thread(thread_id: str):
    result = get_store().trash_thread(thread_id)
    get_runner().cancel_tasks(result["cancelled_task_ids"])
    return {"deleted": True, "recoverable": True}


@router.post("/trash/{thread_id}/restore")
def restore_thread(thread_id: str):
    return get_store().restore_thread(thread_id)


class PurgeInput(BaseModel):
    confirm_thread_id: str


@router.post("/trash/{thread_id}/purge")
def purge_research(thread_id: str, body: PurgeInput):
    return get_runner().purge(thread_id, body.confirm_thread_id)


class FeedbackContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: Literal["research", "measurement_planning"]
    model: str = Field(default='', max_length=120)
    language: Literal["en", "zh"] = "en"


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["problem", "idea", "research_quality"] = "problem"
    text: str = Field(min_length=5, max_length=5000)
    thread_id: Optional[str] = Field(default=None, max_length=80)
    client_id: Optional[str] = Field(default=None, min_length=16, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(default='', max_length=140)
    reply_email: str = Field(default='', max_length=254)
    context: Optional[FeedbackContext] = None

    @field_validator('text', 'title', 'reply_email')
    @classmethod
    def trim_text(cls, value):
        return value.strip()

    @field_validator('text')
    @classmethod
    def enough_detail(cls, value):
        if len(value) < 5:
            raise ValueError('Please add a little more detail to your feedback.')
        return value

    @field_validator('reply_email')
    @classmethod
    def valid_email(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError('Enter a valid email address, or leave it blank.')
        return value


@router.post("/feedback")
def feedback(body: FeedbackInput, request: Request):
    user = request.state.ampilot_user
    return accounts().feedback(
        user["id"], body.category, body.text, body.thread_id, client_id=body.client_id,
        title=body.title, reply_email=body.reply_email,
        context=body.context.model_dump() if body.context else None,
        validate_thread=lambda: get_store().snapshot(body.thread_id, compact=True))


@router.get("/threads/{thread_id}")
def thread(thread_id: str):
    return get_store().snapshot(thread_id,compact=True)


@router.patch("/threads/{thread_id}")
def update_thread(thread_id: str,body: dict):
    if set(body)-{"title","archived"}:
        raise ValueError("Unknown field")
    if "title" in body and (not isinstance(body["title"],str) or not body["title"].strip()):
        raise ValueError("A name is required.")
    if "archived" in body and not isinstance(body["archived"],bool):
        raise ValueError("Archived must be true or false.")
    return get_store().update_thread(thread_id,**body)


@router.post("/threads/{thread_id}/messages")
def message(thread_id: str,body: MessageInput):
    permitted_engine(body.engine)
    model = permitted_model(body.model)
    effort = selected_effort(body.reasoning_effort, {**model_config(), "model":model})
    if not body.text.strip():
        raise ValueError("Enter a question or direction.")
    task, created = get_store().submit(
        thread_id, body.text, body.client_id, body.attachment_ids, body.question_id,
        model=model, reasoning_effort=effort, approved_deliverables=body.approved_deliverables,
        reply_to=body.reply_to, reply_choice=body.reply_choice,
    )
    if created:
        get_runner().submit(thread_id,task["id"],body.engine)
    return {"task":task,"created":created}


@router.post("/threads/{thread_id}/stop")
def stop(thread_id: str):
    get_store().snapshot(thread_id, compact=True)
    return {"cancelled":get_runner().cancel(thread_id)}


@router.post("/threads/{thread_id}/tasks/{task_id}/retry")
def retry_task(thread_id: str,task_id: str,body: RetryInput):
    permitted_engine(body.engine)
    store = get_store()
    with store.connect() as db:
        original = store.require(db, "tasks", task_id, thread_id)
    model = permitted_model(body.model or original["model"])
    if body.reasoning_effort is None and model == original["model"] and original["reasoning_effort"]:
        effort = original["reasoning_effort"]
    else:
        effort = selected_effort(body.reasoning_effort, {**model_config(), "model":model})
    task,created=store.retry(thread_id,task_id,body.client_id,model=model,reasoning_effort=effort)
    if created:
        get_runner().submit(thread_id,task["id"],body.engine)
    return {"task":task,"created":created}


@router.get("/threads/{thread_id}/events")
async def events(thread_id: str,request: Request,after: int = 0):
    snapshot=get_store().snapshot(thread_id,compact=True)
    active_tasks={task["id"] for task in snapshot["tasks"] if task["status"] in {"queued","running"}}
    cursor=max(after,int(request.headers.get("last-event-id","0") or 0))
    async def stream():
        nonlocal cursor
        while not await request.is_disconnected():
            if auth_required() and not (guest.identity(request.cookies.get(guest.COOKIE)) if guest.enabled() else await asyncio.to_thread(accounts().session, request.cookies.get(COOKIE))):
                yield 'event: session.ended\ndata: {}\n\n'
                return
            try:
                rows=await asyncio.to_thread(get_store().events,thread_id,cursor)
            except KeyError:
                yield 'event: thread.deleted\ndata: {}\n\n'
                return
            if rows:
                for row in rows:
                    cursor=row["seq"]
                    if row["kind"] in {"task.queued","task.started"}:
                        active_tasks.add(row["task_id"])
                    elif row["kind"] in {"task.completed","task.waiting","task.cancelled","task.interrupted","task.failed"}:
                        active_tasks.discard(row["task_id"])
                    yield "id: "+str(cursor)+"\nevent: update\ndata: "+json.dumps(row,ensure_ascii=False)+"\n\n"
            else:
                yield ": heartbeat\n\n"
            # Keep token updates timely during a response; idle workspaces poll less often.
            await asyncio.sleep(.12 if active_tasks else .5)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})


@router.post("/threads/{thread_id}/files")
async def upload(thread_id: str,request: Request):
    get_store().snapshot(thread_id)
    name=Path(unquote(request.headers.get("x-file-name","file.txt")).replace("\\","/")).name[:180]
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>MAX_BYTES:
            raise ValueError("The file exceeds 8 MB. Split it before uploading.")
    try:
        payload=await asyncio.to_thread(parse_file,name,bytes(data))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("The file could not be read. Check its format and contents.") from exc
    ident=uid("file"); directory=runtime_root()/"studio-files"/thread_id
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(ident+Path(name).suffix.lower())
    path.write_bytes(data)
    try:
        get_store().add_attachment(thread_id,name,str(path),payload,ident)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"id":ident,"name":name,"payload":payload}


@router.get("/threads/{thread_id}/files/{file_id}/download")
def download_file(thread_id: str,file_id: str):
    row=get_store().attachment(thread_id,file_id)
    return FileResponse(row["path"],filename=row["name"],media_type="application/octet-stream",headers={"X-Content-Type-Options":"nosniff"})


@router.get("/threads/{thread_id}/files/{file_id}/sbol")
def download_sbol(thread_id: str, file_id: str, fmt: str = "turtle"):
    """A saved construct, as SBOL 3.

    Synthetic biology has a data standard, and a workbench that emits only GenBank
    makes every other tool in the field re-parse a flat file to find out what it built.
    The conversion follows SynBioDex's own GenBank converter; what SBOL has no field
    for -- topology, a CDS translation -- rides as a named annotation rather than
    being dropped.
    """
    row = get_store().attachment(thread_id, file_id)
    if (row.get("payload") or {}).get("format") != "genbank":
        raise HTTPException(400, "Only a saved GenBank construct can be exported as SBOL; this file is not one.")
    try:
        from amp.constructs.sbol import genbank_to_sbol3, SERIALIZATIONS
    except ImportError:
        raise HTTPException(503, "SBOL export needs the sbol3 package: pip install -r requirements.txt")
    if fmt not in SERIALIZATIONS:
        raise HTTPException(400, f"Unknown SBOL serialization {fmt!r}. Choose one of: {', '.join(SERIALIZATIONS)}.")
    text = Path(row["path"]).read_text(encoding="utf-8-sig")
    _, media, suffix = SERIALIZATIONS[fmt]
    document = genbank_to_sbol3(text, fmt=fmt)
    name = Path(row["name"]).stem + suffix
    return Response(document, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Content-Type-Options": "nosniff"})


@router.get("/threads/{thread_id}/files/{file_id}/rows")
def file_rows(thread_id: str, file_id: str, response: Response, offset: int = 0, limit: int = 200, q: str = ""):
    """Paged access to a saved table's own rows.

    The conversation snapshot deliberately truncates attachment rows to 30 so a
    large file never rides along into model context. The workspace preview read
    from that same snapshot, so a recommended candidate past row 30 could not be
    reached at all -- the sequences were saved, just not displayable.
    """
    payload = get_store().attachment(thread_id, file_id)["payload"]
    rows = payload.get("rows") or []
    needle = q.strip().casefold()
    if needle:
        rows = [row for row in rows if any(needle in str(value or "").casefold() for value in row.values())]
    window = rows[max(0, offset):max(0, offset) + max(1, min(limit, 500))]
    response.headers['Cache-Control'] = 'no-store'
    return {"columns": payload.get("columns") or [], "rows": window, "offset": max(0, offset),
            "matched": len(rows), "total": payload.get("row_count") or len(payload.get("rows") or [])}


@router.get("/threads/{thread_id}/files/{file_id}/peptides")
def view_peptides(thread_id: str, file_id: str, response: Response, candidate_ids: str = ""):
    from studio.peptides import annotated_packet
    response.headers['Cache-Control'] = 'no-store'
    wanted = [part for part in (candidate_ids or "").split(",") if part.strip()][:64]
    return annotated_packet(get_store(), thread_id, file_id, [part.strip() for part in wanted] or None)


@router.get("/sequence-references")
def sequence_references(query: str = "", provider: Literal["catalog", "ncbi"] = "catalog"):
    from studio.references import search_references
    return search_references(query, provider)


class ReferenceInput(BaseModel):
    reference_id: str = Field(min_length=1, max_length=120)


@router.post("/threads/{thread_id}/sequence-references")
def import_sequence_reference(thread_id: str, body: ReferenceInput):
    from studio.references import import_reference
    return import_reference(get_store(), thread_id, body.reference_id)


@router.get("/threads/{thread_id}/sequence-embeds/{target_id}")
def sequence_embed(thread_id: str, target_id: str, version: Optional[int] = Query(None, ge=1)):
    from studio.sequence_embed import packet_for_target, standalone_map, script_hash
    packet = packet_for_target(get_store(), thread_id, target_id, version)
    if packet is None:
        # A saved construct concept is valid, but has no DNA coordinates to embed.
        # Keep its workspace link usable without presenting a failed/empty map.
        return Response(status_code=204)
    return Response(standalone_map(packet), media_type="text/html", headers={
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-" + script_hash() + "'; sandbox allow-scripts; frame-ancestors 'self'"})


@router.get("/threads/{thread_id}/files/{file_id}/sequence-view")
def sequence_view(thread_id: str,file_id: str,construct_id: Optional[str] = None, construct_version: Optional[int] = Query(None, ge=1)):
    # This local browser endpoint is deliberately not exposed as an agent tool.
    from studio.sequence_view import sequence_view as render_data
    return render_data(get_store(),thread_id,file_id,construct_id,construct_version)


class ConstructSequenceInput(BaseModel):
    attachment_id: Optional[str] = None
    role: Literal["candidate_construct", "backbone_reference", "unlinked"]
    target_candidate_ids: list[str] = Field(default_factory=list, max_length=8)
    note: str = Field(default="", max_length=1500)
    version: int = Field(ge=1)
    base_revision: int = Field(ge=1)
    client_id: str = Field(min_length=8, max_length=100)


@router.post("/threads/{thread_id}/constructs/{item_id}/sequence-link")
def save_construct_sequence_link(thread_id: str, item_id: str, body: ConstructSequenceInput):
    from studio.construct_sequences import link_construct_sequence
    row = link_construct_sequence(get_store(), thread_id, item_id, **body.model_dump())
    if row.get("cancelled_task_ids"):
        get_runner().cancel_tasks(row["cancelled_task_ids"])
    return row


@router.get("/threads/{thread_id}/constructs/{item_id}/sequence-history")
def construct_sequence_history(thread_id: str, item_id: str):
    return get_store().construct_sequence_history(thread_id, item_id)


@router.get("/sequence-examples/puc19")
def sequence_example():
    from studio.sequence_view import reference_sequence_view
    return reference_sequence_view()


@router.post("/threads/{thread_id}/files/{file_id}/preview")
def preview(thread_id: str,file_id: str,body: dict):
    return validate_measurements(get_store().attachment(thread_id,file_id)["payload"],body.get("mapping"))


@router.post("/threads/{thread_id}/files/{file_id}/import")
def import_results(thread_id: str,file_id: str,body: dict):
    result=validate_measurements(get_store().attachment(thread_id,file_id)["payload"],body.get("mapping"))
    if not result["rows"]:
        raise ValueError("This file contains no rows to import.")
    if result["blocked"]:
        raise ValueError(f"{result['blocked']} rows need attention before import.")
    return {"imported":get_store().import_measurements(thread_id,file_id,result["rows"])}


@router.post("/threads/{thread_id}/documents")
def create_document(thread_id: str,body: DocumentInput):
    return get_store().save_artifact(thread_id,body.title,body.content)


@router.put("/threads/{thread_id}/documents/{artifact_id}")
def update_document(thread_id: str,artifact_id: str,body: DocumentInput):
    return get_store().save_artifact(thread_id,body.title,body.content,artifact_id=artifact_id,version=body.version)


@router.get("/threads/{thread_id}/documents/{artifact_id}/versions")
def versions(thread_id: str,artifact_id: str):
    return get_store().versions(thread_id,artifact_id)


class DocumentReviewInput(BaseModel):
    version: int = Field(ge=1)
    context_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    note: str = Field(min_length=1,max_length=2000)
    client_id: str = Field(min_length=8,max_length=100)


@router.get("/threads/{thread_id}/documents/{artifact_id}/review")
def document_review(thread_id: str,artifact_id: str):
    return get_store().document_review(thread_id,artifact_id)


@router.post("/threads/{thread_id}/documents/{artifact_id}/review")
def record_document_review(thread_id: str,artifact_id: str,body: DocumentReviewInput):
    return get_store().record_document_review(thread_id,artifact_id,**body.model_dump())


@router.get("/threads/{thread_id}/research/{item_id}")
def research_item(thread_id: str,item_id: str, version: Optional[int] = Query(None, ge=1)):
    item=get_store().item(thread_id,item_id,version=version)
    if item.get("kind")=="evaluation":
        from studio.research import normalize_evaluation_display
        item={**item,"payload":normalize_evaluation_display(item["payload"],get_store().snapshot(thread_id).get("measurements"))}
    return item


@router.get("/threads/{thread_id}/research/{item_id}/figure")
def research_figure(thread_id: str,item_id: str):
    item=get_store().item(thread_id,item_id)
    if item["kind"]!="figure":
        raise ValueError("This research material is not a figure.")
    return Response(item["payload"]["svg"],media_type="image/svg+xml",headers={"X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; sandbox"})


@router.get("/threads/{thread_id}/documents/{artifact_id}/export")
def export_document(thread_id: str,artifact_id: str,request: Request,format: str = "html",download: bool = True):
    from studio.reports import report_html
    from urllib.parse import quote
    snapshot=get_store().snapshot(thread_id)
    doc=next((a for a in snapshot["artifacts"] if a["id"]==artifact_id),None)
    if not doc:
        raise KeyError("Document not found")
    if format not in {"html","md","bundle"}:
        raise ValueError("Choose HTML, Markdown or an editable bundle.")
    if format=="bundle":
        from studio.exports import markdown_bundle
        filename=quote(doc["title"][:100],safe="")+".zip"
        return Response(markdown_bundle(get_store(),thread_id,artifact_id,snapshot=snapshot,workspace_url=str(request.base_url)),media_type="application/zip",headers={"Content-Disposition":"attachment; filename*=UTF-8''"+filename,"X-Content-Type-Options":"nosniff"})
    from studio.links import pin_document_sequence_links
    from runtime.studio_document_review import review_markdown
    content=report_html(get_store(),thread_id,artifact_id,snapshot=snapshot,workspace_url=str(request.base_url)) if format=="html" else pin_document_sequence_links(doc["content"],thread_id,doc.get("sequence_versions",{})) + review_markdown(doc)
    filename=quote(doc["title"][:100],safe="")+"."+format
    from studio.sequence_embed import script_hash
    return Response(content,media_type="text/html" if format=="html" else "text/markdown",headers={"Content-Disposition":("attachment" if download else "inline")+"; filename*=UTF-8''"+filename,"X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-"+script_hash()+"'; sandbox allow-scripts"})


@router.post("/threads/{thread_id}/proposals/{proposal_id}")
def proposal(thread_id: str,proposal_id: str,body: dict):
    if body.get("action") not in {"accept","dismiss"}:
        raise ValueError("Choose adopt or dismiss.")
    row = get_store().resolve_proposal(thread_id,proposal_id,body["action"]=="accept")
    if row.get("cancelled_task_ids"):
        get_runner().cancel_tasks(row["cancelled_task_ids"])
    return row


@router.post("/threads/{thread_id}/decisions/{decision_id}/undo")
def undo_decision(thread_id: str,decision_id: str):
    cancelled = get_store().undo_decision(thread_id,decision_id)
    if cancelled:
        get_runner().cancel_tasks(cancelled)
    return {"revoked":True}


@router.get("/threads/{thread_id}/export")
def export(thread_id: str,format: str = "markdown"):
    snapshot=get_store().snapshot(thread_id)
    if format=="csv":
        buffer=io.StringIO(); fields=["candidate_id","endpoint","value","qualifier","unit","condition","organism","evidence_type"]
        writer=csv.DictWriter(buffer,fieldnames=fields,extrasaction="ignore"); writer.writeheader()
        for row in snapshot["measurements"]:
            payload=dict(row["payload"])
            for key,value in payload.items():
                if isinstance(value,str) and value[:1] in {"=","+","-","@"}:
                    payload[key]="'"+value
            writer.writerow(payload)
        return Response("\ufeff"+buffer.getvalue(),media_type="text/csv; charset=utf-8",headers={"Content-Disposition":"attachment; filename=ampilot-results.csv"})
    lines=["# "+snapshot["thread"]["title"]]
    for m in snapshot["messages"]:
        lines.extend(["\n## "+("You" if m["role"]=="user" else "AMPilot"),m["text"]])
    for a in snapshot["artifacts"]:
        lines.extend(["\n## "+a["title"]+" · v"+str(a["version"]),a["content"]])
    lines.append("\n## Sources")
    for s in snapshot["sources"]:
        lines.append(f"- {s['id']} · {s['title']} · {s.get('url','')} · Reviewed coverage: {s.get('coverage','metadata')}")
    return Response("\n\n".join(lines),media_type="text/markdown; charset=utf-8",headers={"Content-Disposition":"attachment; filename=ampilot-research.md"})


@router.get("/tools")
def tools():
    return [s for s in TOOL_SPECS if s["name"] not in MUTATING_TOOLS]


@router.post("/threads/{thread_id}/tools/{name}")
def call_tool(thread_id: str,name: str,body: dict):
    return StudioTools(get_store(),thread_id).call(name,body)


@router.get("/legacy")
def legacy():
    from runtime.run_store import RunStore
    return RunStore(runtime_root()/"runs.json").list_runs(limit=100)


@router.post("/legacy/{run_id}/import")
def legacy_import(run_id: str):
    from runtime.run_store import RunStore
    from runtime.event_store import EventStore
    run=RunStore(runtime_root()/"runs.json").get_run(run_id)
    if not run:
        raise KeyError(run_id)
    title=run.get("title") or run.get("user_goal") or "Previous research"
    thread=get_store().create_thread(title[:140])
    # Preserve the old session as source material, not as trusted decisions.
    text="Source: previous research "+run_id+"\n\nOriginal question: "+run.get("user_goal","")+"\n\nPrevious automatic selections need review. No earlier route decision was adopted automatically."
    for event in EventStore(runtime_root()/"events.jsonl").list_events(run_id=run_id,limit=100):
        payload=event.get("payload") or {}
        if event.get("type") in {"user_followup_submitted","knowledge_answer_completed"}:
            content=payload.get("query") or payload.get("answer") or ""
            if content:
                text+="\n\n"+str(content)
    get_store().save_artifact(thread["id"],"Previous research notes",text[:150000],author="import")
    return thread
