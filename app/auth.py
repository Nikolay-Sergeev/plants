from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Request, Response

from app.config import (
    API_FAIL_LIMIT,
    API_FAIL_WINDOW_SECONDS,
    API_LIMIT,
    API_WINDOW_SECONDS,
    COOKIE,
    LOGIN_LIMIT,
    LOGIN_WINDOW_SECONDS,
    PBKDF2_ITERATIONS,
    QUICK_FAIL_LIMIT,
    QUICK_FAIL_WINDOW_SECONDS,
    SESSION_DAYS,
)
from app.database import db, now_iso

_login_failures: dict[str, deque[float]] = defaultdict(deque)
_quick_failures: dict[str, deque[float]] = defaultdict(deque)
_login_lock = threading.Lock()
_api_calls: dict[str, deque[float]] = defaultdict(deque)
_api_failures: dict[str, deque[float]] = defaultdict(deque)
_api_lock = threading.Lock()


def client_ip(request: Request) -> str:
    # Uvicorn swaps in the real client address only when the proxy is trusted
    # (FORWARDED_ALLOW_IPS), so this is safe to rate limit on.
    return request.client.host if request.client else "unknown"


def _window(hits: deque[float], limit: int, window: int, count: bool) -> int:
    now = time.monotonic()
    while hits and now - hits[0] >= window:
        hits.popleft()
    if len(hits) >= limit:
        return max(1, int(window - (now - hits[0])) + 1)
    if count:
        hits.append(now)
    return 0


def quick_retry_after(ip: str) -> int:
    with _api_lock:
        return _window(_quick_failures[ip], QUICK_FAIL_LIMIT, QUICK_FAIL_WINDOW_SECONDS, False) or _window(
            _api_calls[f"quick:{ip}"], API_LIMIT, API_WINDOW_SECONDS, True
        )


def record_quick_failure(ip: str) -> None:
    with _api_lock:
        _quick_failures[ip].append(time.monotonic())


def login_retry_after(ip: str) -> int:
    with _login_lock:
        return _window(_login_failures[ip], LOGIN_LIMIT, LOGIN_WINDOW_SECONDS, False)


def record_login_failure(ip: str) -> None:
    with _login_lock:
        _login_failures[ip].append(time.monotonic())


def clear_login_failures(ip: str) -> None:
    with _login_lock:
        _login_failures.pop(ip, None)


def clean_username(value: str) -> str:
    value = (value or "").strip()
    if not (3 <= len(value) <= 40) or not all(ch.isalnum() or ch in "._-" for ch in value):
        raise HTTPException(
            400,
            "Username must be 3-40 characters using letters, numbers, dots, dashes, or underscores",
        )
    return value


def password_record(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    if len(password or "") < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return digest.hex(), salt.hex()


def verify_password(password: str, expected: str, salt: str) -> bool:
    try:
        digest, _ = password_record(password, salt)
    except HTTPException:
        return False
    return hmac.compare_digest(digest, expected)


def public_user(row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "is_admin": bool(row["is_admin"]),
        "active": bool(row["active"]),
    }


# A session started by signing in with an API token may only do what the bearer
# token API (v1) can do: read plants and rooms, add plants and tasks, log care,
# snooze, and add photos. Settings, users, tokens, notifications, backup, push,
# weather, photo reads, timelines, interval edits, and deletes all need a
# username-and-password sign-in. Anything not listed here is denied by default.
TOKEN_SESSION_ALLOWED = (
    ("GET", re.compile(r"/api/docs")),
    ("GET", re.compile(r"/api/openapi\.json")),
    ("GET", re.compile(r"/api/me")),
    ("GET", re.compile(r"/api/plants")),
    ("POST", re.compile(r"/api/plants")),
    ("GET", re.compile(r"/api/plants/\d+")),
    ("PUT", re.compile(r"/api/plants/\d+")),
    ("POST", re.compile(r"/api/plants/\d+/tasks")),
    ("POST", re.compile(r"/api/plants/\d+/events")),
    ("POST", re.compile(r"/api/plants/\d+/main-photo")),
    ("POST", re.compile(r"/api/plants/\d+/snooze")),
    ("POST", re.compile(r"/api/tasks/\d+/(done|skip|snooze|unsnooze)")),
    ("POST", re.compile(r"/api/care/batch")),
    ("GET", re.compile(r"/api/due")),
    ("GET", re.compile(r"/api/rooms")),
    ("GET", re.compile(r"/api/library")),
    ("GET", re.compile(r"/api/care-suggestion")),
)


def token_session_allowed(request: Request) -> bool:
    path = request.url.path.rstrip("/") or "/"
    return any(method == request.method and pattern.fullmatch(path) for method, pattern in TOKEN_SESSION_ALLOWED)


def current_user(request: Request, admin: bool = False) -> sqlite3.Row:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not signed in")
    with db() as c:
        row = c.execute(
            """SELECT u.*, s.via_token AS token_session FROM sessions s JOIN users u ON u.id=s.user_id
            WHERE s.token_hash=? AND s.expires_at>? AND u.active=1""",
            (hashlib.sha256(token.encode()).hexdigest(), now_iso()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Session expired")
    if row["token_session"] and not token_session_allowed(request):
        raise HTTPException(
            403,
            "This session is signed in with an API token and is limited to what the token API can do. "
            "Sign in with a username and password for full access.",
        )
    if admin and not row["is_admin"]:
        raise HTTPException(403, "Administrator access required")
    return row


def set_session(response: Response, user_id: int, via_token: bool = False) -> None:
    raw = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires_at<=?", (now_iso(),))
        c.execute(
            "INSERT INTO sessions(token_hash,user_id,expires_at,created_at,via_token) VALUES(?,?,?,?,?)",
            (hashlib.sha256(raw.encode()).hexdigest(), user_id, expires.isoformat(), now_iso(), int(via_token)),
        )
    response.set_cookie(
        COOKIE,
        raw,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="strict",
        secure=os.getenv("PLANTS_COOKIE_SECURE", "false").lower() == "true",
        path="/",
    )


def token_auth(request: Request) -> tuple[sqlite3.Row, sqlite3.Row]:
    """Authenticate a bearer API token. Returns (token, owning user)."""
    auth = request.headers.get("authorization", "")
    ip = client_ip(request)
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    token_hash = hashlib.sha256(auth[7:].strip().encode()).hexdigest()
    with db() as c:
        row = c.execute(
            "SELECT * FROM api_tokens WHERE token_hash=? AND revoked=0", (token_hash,)
        ).fetchone()
        user = (
            c.execute("SELECT * FROM users WHERE id=? AND active=1", (row["created_by"],)).fetchone()
            if row
            else None
        )
    if not row:
        with _api_lock:
            retry = _window(_api_failures[ip], API_FAIL_LIMIT, API_FAIL_WINDOW_SECONDS, False)
            if not retry:
                _api_failures[ip].append(time.monotonic())
        if retry:
            raise HTTPException(
                429, "Too many failed API attempts. Try again later.", headers={"Retry-After": str(retry)}
            )
        raise HTTPException(401, "Invalid API token", headers={"WWW-Authenticate": "Bearer"})
    if not user:
        raise HTTPException(403, "Token owner is inactive")
    with _api_lock:
        retry = _window(_api_calls[token_hash], API_LIMIT, API_WINDOW_SECONDS, True)
    if retry:
        raise HTTPException(
            429, "API rate limit exceeded. Try again later.", headers={"Retry-After": str(retry)}
        )
    with db() as c:
        c.execute("UPDATE api_tokens SET last_used_at=? WHERE id=?", (now_iso(), row["id"]))
    return row, user


def token_owner(raw: str) -> sqlite3.Row | None:
    """Compare all active token hashes without early exit or variable-time equality."""
    digest = hashlib.sha256(raw.encode()).hexdigest()
    owner_id = None
    with db() as c:
        for token in c.execute("SELECT token_hash, created_by FROM api_tokens WHERE revoked=0"):
            if hmac.compare_digest(digest, token["token_hash"]):
                owner_id = token["created_by"]
        if owner_id is None:
            return None
        return c.execute("SELECT * FROM users WHERE id=? AND active=1", (owner_id,)).fetchone()
