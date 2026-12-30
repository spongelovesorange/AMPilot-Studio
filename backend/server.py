"""AMPilot application: conversational research, database and shared assets."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import sys
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

PROJECT_ROOT = Path(__file__).resolve().parents[1]
for path in (PROJECT_ROOT / "backend", PROJECT_ROOT / "packages" / "amp-select"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# Explicit process configuration wins over both local files.
_explicit_env = dict(os.environ)
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(PROJECT_ROOT / ".env.local", override=True)
os.environ.update(_explicit_env)
del _explicit_env

# Checked here, once the environment is whole and before anything reads a value out of it.
# A timeout that is not a number should stop the server in its first second rather than
# eleven minutes into a generation a researcher is waiting on. Every variable AMPilot reads
# is declared in runtime/settings.py with its type and what it does.
from runtime.settings import check as check_the_configuration

check_the_configuration()

from api.amp_database import router as database_router
from api.library import router as library_router
from api.tools import router as tools_router
from api.studio import get_store, router as studio_router
from api.auth import router as auth_router
from runtime.access import WorkspaceAccess, auth_required
from runtime import guest
from runtime.project_paths import runtime_root
from runtime.logging_config import bind_request_context, configure_logging, get_logger, reset_request_context

configure_logging()
logger = get_logger("ampilot.server")
request_logger = get_logger("ampilot.http")


@contextlib.asynccontextmanager
async def app_lifespan(_app):
    if not auth_required():
        get_store()
    async def expire_guest_caches():
        while True:
            await asyncio.sleep(60)
            await asyncio.to_thread(guest.cleanup)
    if guest.enabled():
        # A browser checkpoint can lag the latest committed write. Keep the
        # ordinary idle expiry and recover interrupted jobs on first access.
        guest.cleanup()
    guest_cleaner = asyncio.create_task(expire_guest_caches()) if guest.enabled() else None
    logger.info("Application startup complete.", extra={"event": "app.startup"})
    try:
        yield
    finally:
        if guest_cleaner:
            guest_cleaner.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await guest_cleaner
        logger.info("Application shutdown complete.", extra={"event": "app.shutdown"})


# The spec is the contract. Routes under /api/v1 are published for other teams to call
# and are versioned for that reason; everything else drives this workbench's own
# interface and is not promised to anyone.
app = FastAPI(
    title="AMPilot",
    version="1.0",
    lifespan=app_lifespan,
    description=(
        "An antimicrobial-peptide design workbench that keeps the researcher in the loop.\n\n"
        "**`/api/v1` is published for other projects to use.** It is deterministic, local and "
        "stateless: no language model is called, nothing is stored, and no account is needed. "
        "It computes what a peptide's numbers are and which model produced each one, how to "
        "measure it so the number means something, a real expression construct for it in "
        "GenBank and SBOL, and what the curated corpus says with the provenance attached.\n\n"
        "Everything else exists to drive the workbench's own interface, requires a session, "
        "and may change without notice.\n\n"
        "Source: https://gitlab.igem.org/2026/software/xjtlu-software/ampilot · Apache-2.0"
    ),
    openapi_tags=[
        {"name": "tools", "description": "Published for other projects. No account, no state, no model calls."},
        {"name": "studio", "description": "This workbench's own interface. Requires a session."},
    ],
)
# Cross-origin access, for /api/v1 and nowhere else.
#
# The tools API is published to be called from someone else's page, and a browser will
# not let that happen without these headers -- so without them the API is usable from
# curl and unusable from any web tool another team writes. The workbench routes must
# never get them: those carry a session cookie, and cross-origin access to a surface
# that acts on a logged-in researcher's behalf is the thing the same-origin policy
# exists to prevent.
#
# `Allow-Origin: *` is only safe because credentials are deliberately not allowed with
# it. The two together are the classic mistake -- a wildcard origin plus credentials
# would let any page on the internet make authenticated requests as the visitor. With
# no credentials the browser sends no cookie, so there is no authority to borrow, which
# is the same reason this surface needs no account in the first place.
PUBLIC_API = "/api/v1"
CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "content-type",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
}


@app.middleware("http")
async def public_api_is_callable_from_a_browser(request, call_next):
    path = request.url.path
    if not (path == PUBLIC_API or path.startswith(PUBLIC_API + "/")):
        return await call_next(request)
    if request.method == "OPTIONS":                      # preflight, answered here
        return Response(status_code=204, headers=CORS_HEADERS)
    response = await call_next(request)
    response.headers.update(CORS_HEADERS)
    return response


app.add_middleware(WorkspaceAccess)
app.include_router(auth_router)
app.include_router(studio_router)
app.include_router(database_router)
app.include_router(library_router)
app.include_router(tools_router)


@app.middleware("http")
async def log_http_requests(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    path = request.url.path
    tokens = bind_request_context(request_id, request.method, path)
    started = time.perf_counter()
    status_code = 500
    exception_logged = False
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["x-request-id"] = request_id
        if path == "/" or path.endswith(".html") or path.startswith("/public/"):
            response.headers["cache-control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["pragma"] = "no-cache"
        return response
    except Exception:
        exception_logged = True
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        request_logger.exception(
            "HTTP request failed.",
            extra={
                "event": "http.request.failed",
                "request_id": request_id,
                "method": request.method,
                "path": path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "client": request.client.host if request.client else "-",
                "query_keys": sorted(request.query_params.keys()),
            },
        )
        raise
    finally:
        if not exception_logged:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            level = logging.ERROR if status_code >= 500 else logging.WARNING if status_code >= 400 else logging.INFO
            request_logger.log(
                level,
                "HTTP request completed.",
                extra={
                    "event": "http.request.completed",
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "client": request.client.host if request.client else "-",
                    "query_keys": sorted(request.query_params.keys()),
                },
            )
        reset_request_context(tokens)


@app.get("/api/health", tags=["system"])
def health():
    """Liveness, which revision is actually serving, and which runtime it is serving FROM.

    Three verification rounds were spent on code that had been committed but not restarted --
    a pI fix, then the testing-conditions timing, then the stage-scope rule. Each time the
    fix was correct, the running process predated it, and the next test looked like the fix
    had failed. Reporting the revision makes that one call instead of a guess.

    The runtime name is here for the same reason, after the same kind of hour. Which database
    a server is serving is set by AEGIS_RUNTIME_ROOT in the worktree's gitignored `.env`, which
    `server.py` loads into os.environ AT STARTUP -- so it was never inherited from the shell,
    `ps eww` showed nothing, and a throwaway script that never loads `.env` resolves a
    DIFFERENT root. In the dev worktree that other root is a 245 KB leftover with zero threads
    sitting beside the 342 MB live one, so reading it makes the research look like it never
    happened. Only the NAME is reported, never the path: it answers "which database" without
    putting a home directory in a public response.
    """
    return {"status": "ok", "service": "ampilot", "title": "AMPilot", "revision": _revision(),
            "runtime": runtime_root().name}


def _read_revision():
    """Ask git for HEAD. Called ONCE, at import, by the assignment below.

    This was an @lru_cache(maxsize=1) on this function, which is not the same thing and had
    the one hole this endpoint exists to close. A cache fills on the first CALL, and the
    first call is the first /api/health request -- so a process that started at one revision,
    was merged forward while running, and only then served its first health request answered
    with the NEW revision while executing the OLD code. The report was most wrong in exactly
    the situation it was added for.

    Measured on the live server rather than argued: the process was left running, its uptime
    unbroken, while the worktree was merged a77555d -> a521efe. Health went on answering
    a77555d, because a request had already filled the cache. Had the merge come first, the
    same process would have answered a521efe for code committed after it started.

    Resolving at import binds the answer to the interpreter that loaded this module, which is
    the thing a reader of /api/health is asking about. It costs one subprocess per process
    start, not one per request, and it cannot drift afterwards -- `git rev-parse` is never
    run again, which `tests/api/test_local_deployment.py` enforces by making subprocess.run
    raise and asking for the revision anyway.
    """
    try:
        import subprocess
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT,
                              capture_output=True, text=True, timeout=5)
        return head.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


#: The revision this interpreter loaded. Read at import; deliberately never refreshed.
REVISION = _read_revision()


def _revision():
    return REVISION


@app.get("/", include_in_schema=False)
def index():
    index_path = PROJECT_ROOT / "frontend" / "studio-dist" / "index.html"
    if not index_path.exists():
        raise HTTPException(503, "Build the interface first: npm ci && npm run build")
    return FileResponse(index_path)


@app.get("/legacy", include_in_schema=False)
def previous_workspace():
    # Old bookmarks open the current workspace, which can import previous research.
    return RedirectResponse("/", status_code=307)


app.mount("/studio", StaticFiles(directory=str(PROJECT_ROOT / "frontend" / "studio-dist"), check_dir=False), name="studio")
app.mount("/public", StaticFiles(directory=str(PROJECT_ROOT / "frontend" / "public"), html=True), name="public")
