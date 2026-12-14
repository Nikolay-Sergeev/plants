from __future__ import annotations

import hashlib
import secrets
import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import clean_username, current_user, password_record, public_user
from app.config import COOKIE
from app.database import db, now_iso

router = APIRouter()


class UserCreate(BaseModel):
    username: str
    password: str
    is_admin: bool = False


class UserUpdate(BaseModel):
    username: str | None = None
    password: str | None = None
    is_admin: bool | None = None
    active: bool | None = None


@router.get("/api/users")
def list_users(request: Request):
    current_user(request, True)
    with db() as c:
        return [public_user(r) for r in c.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE")]


@router.post("/api/users")
def create_user(body: UserCreate, request: Request):
    current_user(request, True)
    username = clean_username(body.username)
    pw, salt = password_record(body.password)
    try:
        with db() as c:
            uid = c.execute(
                "INSERT INTO users(username,password_hash,salt,is_admin,active,created_at) VALUES(?,?,?,?,1,?)",
                (username, pw, salt, int(body.is_admin), now_iso()),
            ).lastrowid
            return public_user(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Username already exists")


@router.put("/api/users/{item_id}")
def update_user(item_id: int, body: UserUpdate, request: Request):
    actor = current_user(request, True)
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (item_id,)).fetchone()
        if not row:
            raise HTTPException(404, "User not found")
        username = clean_username(body.username) if body.username is not None else row["username"]
        is_admin = int(body.is_admin if body.is_admin is not None else row["is_admin"])
        active = int(body.active if body.active is not None else row["active"])
        if actor["id"] == item_id and (not is_admin or not active):
            raise HTTPException(400, "You cannot deactivate yourself or remove your own administrator access")
        pw, salt = row["password_hash"], row["salt"]
        if body.password:
            pw, salt = password_record(body.password)
        try:
            c.execute(
                "UPDATE users SET username=?,password_hash=?,salt=?,is_admin=?,active=? WHERE id=?",
                (username, pw, salt, is_admin, active, item_id),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Username already exists")
        if not active:
            c.execute("DELETE FROM sessions WHERE user_id=?", (item_id,))
        elif body.password:
            keep = request.cookies.get(COOKIE) if actor["id"] == item_id else None
            keep_hash = hashlib.sha256(keep.encode()).hexdigest() if keep else ""
            c.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?", (item_id, keep_hash))
        return public_user(c.execute("SELECT * FROM users WHERE id=?", (item_id,)).fetchone())


def token_dict(row, raw: str | None = None) -> dict[str, Any]:
    out = {
        "id": row["id"],
        "name": row["name"],
        "prefix": row["prefix"],
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
    }
    if raw is not None:
        out["token"] = raw
    return out


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.get("/api/tokens")
def list_tokens(request: Request):
    user = current_user(request)
    with db() as c:
        if user["is_admin"]:
            rows = c.execute("SELECT * FROM api_tokens WHERE revoked=0 ORDER BY id")
        else:
            rows = c.execute("SELECT * FROM api_tokens WHERE revoked=0 AND created_by=? ORDER BY id", (user["id"],))
        return [token_dict(r) for r in rows]


@router.post("/api/tokens", status_code=201)
def create_token(body: TokenIn, request: Request):
    user = current_user(request)
    raw = "pla_" + secrets.token_urlsafe(32)
    with db() as c:
        tid = c.execute(
            "INSERT INTO api_tokens(name,token_hash,prefix,created_by,created_at) VALUES(?,?,?,?,?)",
            (body.name.strip(), hashlib.sha256(raw.encode()).hexdigest(), raw[:11], user["id"], now_iso()),
        ).lastrowid
        return token_dict(c.execute("SELECT * FROM api_tokens WHERE id=?", (tid,)).fetchone(), raw)


@router.delete("/api/tokens/{item_id}")
def revoke_token(item_id: int, request: Request):
    user = current_user(request)
    with db() as c:
        if user["is_admin"]:
            n = c.execute("DELETE FROM api_tokens WHERE id=?", (item_id,)).rowcount
        else:
            n = c.execute("DELETE FROM api_tokens WHERE id=? AND created_by=?", (item_id, user["id"])).rowcount
        if not n:
            raise HTTPException(404, "Token not found")
    return {"ok": True}
