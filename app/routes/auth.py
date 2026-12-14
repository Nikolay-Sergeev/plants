from __future__ import annotations

import hashlib

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import (
    clean_username,
    clear_login_failures,
    client_ip,
    current_user,
    login_retry_after,
    password_record,
    public_user,
    record_login_failure,
    set_session,
    token_owner,
    verify_password,
)
from app.config import COOKIE
from app.database import db, get_setting, now_iso

router = APIRouter()


class Credentials(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)


class LoginCredentials(BaseModel):
    username: str = Field(default="", max_length=40)
    password: str = Field(default="", max_length=200)
    token: str = Field(default="", max_length=200)


@router.get("/api/status")
def status():
    with db() as c:
        setup_required = c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        name = get_setting(c, "app_name", "Your Plants")
    return {"setup_required": setup_required, "app_name": name}


@router.post("/api/setup")
def setup(body: Credentials, response: Response):
    username = clean_username(body.username)
    pw, salt = password_record(body.password)
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
            raise HTTPException(409, "Setup is already complete")
        uid = c.execute(
            "INSERT INTO users(username,password_hash,salt,is_admin,active,created_at) VALUES(?,?,?,1,1,?)",
            (username, pw, salt, now_iso()),
        ).lastrowid
        c.execute("UPDATE plants SET created_by=? WHERE created_by IS NULL", (uid,))
    set_session(response, uid)
    return {"ok": True}


@router.post("/api/login")
def login(body: LoginCredentials, request: Request, response: Response):
    ip = client_ip(request)
    retry = login_retry_after(ip)
    if retry:
        raise HTTPException(
            429, "Too many login attempts. Try again later.", headers={"Retry-After": str(retry)}
        )
    # The normal password field also accepts a token when Username is empty.
    # Keep the sign-in screen free of token-related controls and hints.
    token_value = body.token or (body.password if not body.username and body.password.startswith("pla_") else "")
    if token_value:
        with db() as c:
            enabled = get_setting(c, "feature_token_login", "1") == "1"
        row = token_owner(token_value) if enabled and not body.username and not (body.token and body.password) else None
    else:
        with db() as c:
            row = c.execute(
                "SELECT * FROM users WHERE username=? COLLATE NOCASE", (body.username.strip(),)
            ).fetchone()
        if not row or not row["active"] or not verify_password(body.password, row["password_hash"], row["salt"]):
            row = None
    if not row:
        record_login_failure(ip)
        raise HTTPException(401, "Invalid sign-in credentials")
    clear_login_failures(ip)
    set_session(response, row["id"], via_token=bool(token_value))
    return {"user": public_user(row), "token_session": bool(token_value)}


@router.post("/api/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with db() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/api/me")
def me(request: Request):
    user = current_user(request)
    return {**public_user(user), "token_session": bool(user["token_session"])}
