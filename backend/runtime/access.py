"""Invitation-only accounts and the HTTP workspace boundary.

Account paths come from this registry, never a browser-supplied user ID. Shared
reference libraries are separate from each account's SQLite research workspace.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

from runtime.project_paths import runtime_root, workspace_context
from runtime import guest
from contextlib import nullcontext

COOKIE = "ampilot_session"
SESSION_SECONDS = 7 * 24 * 3600
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}
LOCAL_USER = {"id": "local", "username": "Local researcher", "role": "admin", "workspace": "local"}


def auth_required():
    mode = os.getenv("AMPILOT_AUTH_MODE", "required")
    if mode not in {"required", "local", "guest"}:
        raise RuntimeError("AMPILOT_AUTH_MODE must be required, guest or local.")
    return mode != "local"


# The length floor is 8, which is what NIST SP 800-63B asks for a user-chosen secret. The
# same document drops composition rules -- no required digit, case or symbol -- because
# length carries more entropy than complexity and complexity rules push people toward
# workarounds. 600,000 PBKDF2 rounds below is what makes a short secret survivable.
def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return salt + ":" + digest.hex()


class AccountStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "accounts.sqlite"
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, role TEXT NOT NULL, workspace TEXT UNIQUE NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS sessions (
                    digest TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
                    expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS login_attempts (bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, until REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY, account_id TEXT NOT NULL, category TEXT NOT NULL,
                    text TEXT NOT NULL, thread_id TEXT, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback_details (
                    feedback_id TEXT PRIMARY KEY REFERENCES feedback(id) ON DELETE CASCADE,
                    title TEXT NOT NULL DEFAULT '', reply_email TEXT NOT NULL DEFAULT '',
                    context TEXT NOT NULL DEFAULT '{}');
                CREATE TABLE IF NOT EXISTS feedback_requests (
                    account_id TEXT NOT NULL, client_id TEXT NOT NULL,
                    feedback_id TEXT NOT NULL REFERENCES feedback(id) ON DELETE CASCADE,
                    request_hash TEXT NOT NULL, PRIMARY KEY(account_id, client_id));
                CREATE TABLE IF NOT EXISTS model_allowance (day TEXT PRIMARY KEY, used INTEGER NOT NULL);
            """)
        self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def create(self, username, password, *, admin=False, claim_local=False):
        username = username.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", username):
            raise ValueError("Use 3–64 letters, numbers, dots, hyphens or underscores for the account name.")
        if not 8 <= len(password) <= 256:
            raise ValueError("Use a password between 8 and 256 characters.")
        ident = secrets.token_hex(16)
        encoded = password_hash(password)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if claim_local and (not admin or db.execute("SELECT 1 FROM accounts").fetchone()):
                raise ValueError("Only the first administrator can claim existing local research.")
            try:
                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,1)",
                           (ident, username, encoded, "admin" if admin else "researcher", "local" if claim_local else ident))
            except sqlite3.IntegrityError as exc:
                raise ValueError("That account already exists.") from exc
        return ident

    def manage(self, username, *, enabled=None, password=None):
        if password is not None and not 8 <= len(password) <= 256:
            raise ValueError("Use a password between 8 and 256 characters.")
        encoded = password_hash(password) if password is not None else None
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM accounts WHERE username=?", (username.lower(),)).fetchone()
            if not row:
                raise ValueError("Account not found.")
            if enabled is not None:
                db.execute("UPDATE accounts SET enabled=? WHERE id=?", (int(enabled), row["id"]))
            if encoded:
                db.execute("UPDATE accounts SET password=? WHERE id=?", (encoded, row["id"]))
            db.execute("DELETE FROM sessions WHERE account_id=?", (row["id"],))

    def login(self, username, password, peer):
        username = username.strip().lower()
        # Account and connection budgets are persistent; spoofed forwarding headers
        # never choose the rate-limit identity. A shared tunnel has a larger budget.
        buckets = [("user:" + username, 8), ("peer:" + peer, 100)]
        stamp = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM login_attempts WHERE until<?", (stamp,))
            db.execute("DELETE FROM sessions WHERE expires<?", (stamp,))
            for bucket, limit in buckets:
                row = db.execute("SELECT count FROM login_attempts WHERE bucket=?", (bucket,)).fetchone()
                if row and row[0] >= limit:
                    raise HTTPException(429, "Too many sign-in attempts. Try again in 15 minutes.")
            for bucket, _ in buckets:
                db.execute("INSERT INTO login_attempts VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1", (bucket, stamp + 900))
            row = db.execute("SELECT * FROM accounts WHERE username=?", (username,)).fetchone()
        encoded = row["password"] if row else "00" * 16 + ":" + "00" * 32
        matched = hmac.compare_digest(password_hash(password, encoded.split(":")[0]), encoded)
        if not row or not row["enabled"] or not matched:
            raise HTTPException(401, "Account name or password is incorrect.")
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Recheck after the expensive hash, including a concurrent reset/disable.
            current = db.execute("SELECT * FROM accounts WHERE id=?", (row["id"],)).fetchone()
            if not current["enabled"] or current["password"] != encoded:
                raise HTTPException(401, "Account name or password is incorrect.")
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (self.digest(token), row["id"], stamp + SESSION_SECONDS))
            db.execute("DELETE FROM login_attempts WHERE bucket=?", ("user:" + username,))
        return token

    def feedback(self, account_id, category, text, thread_id, *, client_id=None,
                 title='', reply_email='', context=None, validate_thread=None):
        stamp, ident = time.time(), secrets.token_hex(16)
        context_json = json.dumps(context or {}, sort_keys=True, ensure_ascii=False)
        fingerprint = hashlib.sha256(json.dumps(
            [category, text, thread_id, title, reply_email, context_json], ensure_ascii=False
        ).encode()).hexdigest()
        with self.connect() as db:
            # The receipt and idempotency key commit together, including concurrent retries.
            db.execute("BEGIN IMMEDIATE")
            if client_id:
                prior = db.execute("""SELECT f.id, f.created, r.request_hash FROM feedback_requests r
                    JOIN feedback f ON f.id=r.feedback_id WHERE r.account_id=? AND r.client_id=?""",
                    (account_id, client_id)).fetchone()
                if prior:
                    if prior['request_hash'] != fingerprint:
                        raise HTTPException(409, "This submission reference belongs to different feedback. Start a new submission.")
                    return {"id": prior['id'], "saved": True, "created": prior['created']}
            recent = db.execute("SELECT COUNT(*), MIN(created) FROM feedback WHERE account_id=? AND created>?",
                                (account_id, stamp - 86400)).fetchone()
            if recent[0] >= 20:
                wait = max(1, math.ceil(recent[1] + 86400 - stamp))
                raise HTTPException(429, "This feedback was not saved because the daily limit was reached. Keep your draft and try again later.",
                                    headers={"Retry-After": str(wait)})
            if thread_id and validate_thread:
                validate_thread()
            db.execute("INSERT INTO feedback VALUES(?,?,?,?,?,?)", (ident, account_id, category, text, thread_id, stamp))
            db.execute("INSERT INTO feedback_details VALUES(?,?,?,?)", (ident, title, reply_email, context_json))
            if client_id:
                db.execute("INSERT INTO feedback_requests VALUES(?,?,?,?)", (account_id, client_id, ident, fingerprint))
        return {"id": ident, "saved": True, "created": stamp}

    def reserve_model_request(self):
        """Reserve before sending, including retries; not a currency estimate."""
        day = datetime.now(timezone.utc).date().isoformat()
        # Zero is no cap, which is what Settings documents and what the turn allowance beside
        # it already does. max(1, ...) turned the documented "unlimited" into the tightest
        # possible limit -- one model request per day -- and the production plist works around
        # it by setting a hundred million, which is how the confusion shows up on a running
        # server rather than in a test.
        limit = int(os.getenv("AMPILOT_DAILY_MODEL_REQUESTS", "300"))
        if limit <= 0:
            return
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO model_allowance VALUES(?,0)", (day,))
            if db.execute("SELECT used FROM model_allowance WHERE day=?", (day,)).fetchone()[0] >= limit:
                raise RuntimeError("The shared beta model allowance is used for today. Saved research remains available. The allowance resets at 00:00 UTC.")
            db.execute("UPDATE model_allowance SET used=used+1 WHERE day=?", (day,))

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def session(self, token):
        if not token or len(token) > 200:
            return None
        with self.connect() as db:
            row = db.execute("""SELECT a.id,a.username,a.role,a.workspace FROM sessions s
                JOIN accounts a ON a.id=s.account_id WHERE digest=? AND expires>? AND enabled=1""",
                (self.digest(token), time.time())).fetchone()
        return dict(row) if row else None

    def logout(self, token):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (self.digest(token),))

    def workspace_path(self, user):
        key = user["workspace"]
        if key == "local":
            return self.root
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise RuntimeError("Invalid account workspace.")
        path = self.root / "users" / key
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        return path


@lru_cache(maxsize=4)
def _accounts(root):
    return AccountStore(root)


def accounts():
    return _accounts(str(runtime_root().resolve()))


def validate_request(request):
    public_origin = os.getenv("AMPILOT_PUBLIC_ORIGIN", "").rstrip("/")
    public = urlsplit(public_origin)
    if public_origin and (public.scheme != "https" or not public.hostname or public.path or public.query or public.fragment or public.username):
        raise HTTPException(503, "The public address is not configured correctly.")
    allowed = {h.strip() for h in os.getenv("AMPILOT_ALLOWED_HOSTS", "localhost,127.0.0.1,::1,testserver").split(",")}
    if public.hostname:
        allowed.add(public.hostname)
    if request.url.hostname not in allowed:
        raise HTTPException(403, "Open AMPilot at its configured address.")
    if not auth_required():
        peer = request.client.host if request.client else ""
        if peer not in LOCAL_HOSTS or request.url.hostname not in LOCAL_HOSTS or any(k.startswith("x-forwarded-") for k in request.headers):
            raise HTTPException(403, "Local mode is only available on this computer. Enable accounts before sharing AMPilot.")
    # The published tools API is cross-origin by design: it exists to be called from
    # someone else's script. The two checks below defend a session -- an origin a
    # browser would not send from our own page, and a write that did not come from our
    # own client -- and /api/v1 has no session to defend. It is unauthenticated,
    # stateless, and acts for nobody, so there is no authority for a forged request to
    # borrow. Applying them there would only lock out the callers it was published for.
    if str(request.url.path).startswith("/api/v1"):
        return
    origin = request.headers.get("origin")
    expected = public_origin or str(request.base_url).rstrip("/")
    if origin and origin.rstrip("/") != expected:
        raise HTTPException(403, "Open AMPilot to perform this action.")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("x-ampilot-client") != "studio":
        raise HTTPException(403, "Refresh AMPilot and try again.")


def require_admin(request: Request):
    if request.state.ampilot_user["role"] != "admin":
        raise HTTPException(403, "Only the administrator can update the public database.")


class WorkspaceAccess:
    """Pure ASGI middleware keeps identity bound for the entire SSE lifetime."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        request = Request(scope)
        try:
            validate_request(request)
            required = auth_required()
            user = guest.identity(request.cookies.get(guest.COOKIE)) if guest.enabled() else (accounts().session(request.cookies.get(COOKIE)) if required else LOCAL_USER)
            scope.setdefault("state", {})["ampilot_user"] = user
            # /api/v1 is the published tools API: deterministic, local, stateless
            # computation on whatever the caller sends. No model is called, nothing is
            # stored, and no account exists to protect -- gating it would make it
            # useless to the teams it is published for, which is the only reason it
            # exists. Everything else still needs a session.
            public = scope["path"].startswith("/api/v1")
            if not public and scope["path"] not in {"/api/health", "/api/auth/session", "/api/auth/login", "/api/auth/logout", "/api/auth/guest"} and not user:
                raise HTTPException(401, "Sign in to open your research workspace.")
        except HTTPException as exc:
            return await JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers={"Cache-Control": "no-store"})(scope, receive, send)
        path = guest.path_for(user) if guest.enabled() and user else (accounts().workspace_path(user) if required and user else runtime_root())
        token = workspace_context.set(path)
        async def private_send(message):
            if message["type"] == "http.response.start":
                message["headers"] = [(k,v) for k,v in message.get("headers", []) if k.lower() != b"cache-control"] + [(b"cache-control", b"no-store, no-transform"), (b"x-content-type-options", b"nosniff")]
            await send(message)
        try:
            with guest.lease(path) if guest.enabled() and user else nullcontext():
                if guest.enabled() and user and scope["path"].startswith("/api/studio/") and not (path / "studio.sqlite").exists():
                    return await JSONResponse({"detail": "Restore your browser workspace."}, status_code=410)(scope, receive, private_send)
                await self.app(scope, receive, private_send)
        finally:
            workspace_context.reset(token)
