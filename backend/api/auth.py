"""Browser sign-in; invitation management is a host-only CLI operation."""
import asyncio
import os
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from runtime import guest
from runtime.access import accounts, auth_required, COOKIE, SESSION_SECONDS

router = APIRouter(prefix="/api/auth")


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.get("/session")
def session(request: Request):
    user = request.state.ampilot_user
    return {"required": auth_required() and not guest.enabled(), "guest": guest.enabled(), "user": {k: user[k] for k in ("id", "username", "role")} if user else None}


@router.post("/login")
def login(body: LoginInput, request: Request, response: Response):
    if not auth_required() or guest.enabled():
        raise HTTPException(400, "Accounts are disabled in local mode.")
    token = accounts().login(body.username, body.password, request.client.host if request.client else "unknown")
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=bool(os.getenv("AMPILOT_PUBLIC_ORIGIN")) or request.url.scheme == "https", samesite="strict", path="/")
    return {"signed_in": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    accounts().logout(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return {"signed_out": True}


@router.post("/guest")
def open_guest(request: Request, response: Response):
    if not guest.enabled():
        raise HTTPException(404)
    token = request.cookies.get(guest.COOKIE)
    user = guest.identity(token)
    if not user:
        token = guest.new_token()
        user = guest.identity(token)
    response.set_cookie(guest.COOKIE, token, max_age=365*86400, httponly=True,
        secure=bool(os.getenv("AMPILOT_PUBLIC_ORIGIN")) or request.url.scheme == "https", samesite="strict", path="/")
    return {"user": {k: user[k] for k in ("id", "username", "role")}, "exists": (guest.path_for(user) / "studio.sqlite").exists()}


@router.post("/guest/restore")
async def restore_guest(request: Request):
    if not guest.enabled():
        raise HTTPException(404)
    user = request.state.ampilot_user
    path = guest.path_for(user)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > guest.MAX_BYTES + 32:
            raise HTTPException(413, "Local checkpoint exceeds the workspace limit.")
    # A second tab may already have restored this workspace. Never overwrite it.
    from api.studio import _workspace_lock, get_store
    def restore_workspace():
        with _workspace_lock:
            if not (path / 'studio.sqlite').exists():
                path.mkdir(parents=True, exist_ok=True, mode=0o700)
                if data:
                    guest.restore(path, user['id'], bytes(data))
                else:
                    # Nothing of their own to bring back, so this browser is new here.
                    # Give it the published worked example as a real, openable thread
                    # rather than an empty workspace. Never instead of their checkpoint.
                    guest.seed(path)
                get_store()
    await asyncio.to_thread(restore_workspace)
    return {"ready": True}


@router.get("/guest/checkpoint")
def guest_checkpoint(request: Request):
    if not guest.enabled():
        raise HTTPException(404)
    user = request.state.ampilot_user
    path = guest.path_for(user)
    if not (path / 'studio.sqlite').exists():
        raise HTTPException(410, "Restore your browser workspace.")
    # WAL changes whenever a transaction commits; no archive is built when unchanged.
    import hashlib
    versions = []
    for item in sorted(path.glob('studio.sqlite*')):
        try:
            stat = item.stat()
            versions.append((item.name, stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            pass  # SQLite can remove WAL/SHM files as its final connection closes.
    stamp = repr(versions)
    etag = '"' + hashlib.sha256(stamp.encode()).hexdigest() + '"'
    if request.headers.get('if-none-match') == etag:
        return Response(status_code=304)
    return Response(guest.checkpoint(path, user['id']), media_type='application/octet-stream', headers={'ETag': etag})
