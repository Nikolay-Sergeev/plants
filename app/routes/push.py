from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.auth import current_user
from app.database import db, get_setting, now_iso
from app.services.push import (
    B64URL_RE,
    PUSH_MAX_PER_USER,
    push_configured,
    push_endpoint_allowed,
    push_to_rows,
    vapid_keys,
    vapid_problem,
)

router = APIRouter()


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)

    @field_validator("p256dh", "auth")
    @classmethod
    def _b64(cls, v):
        if not B64URL_RE.fullmatch(v):
            raise ValueError("Push keys must be base64url")
        return v


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    keys: PushKeys


class PushEndpointIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


def push_status(c, user_id: int, endpoint: str = "") -> dict[str, Any]:
    devices = c.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id=?", (user_id,)).fetchone()[0]
    this = None
    if endpoint:
        this = c.execute(
            "SELECT last_success_at, last_error FROM push_subscriptions WHERE user_id=? AND endpoint=?",
            (user_id, endpoint),
        ).fetchone()
    return {
        "configured": push_configured(),
        "problem": "" if push_configured() or vapid_problem() == "not set" else vapid_problem(),
        "public_key": vapid_keys()[0] if push_configured() else "",
        "devices": devices,
        "subscribed": this is not None,
        "last_error": this["last_error"] if this else "",
    }


@router.get("/api/push")
def get_push(request: Request, endpoint: str = ""):
    user = current_user(request)
    with db() as c:
        return push_status(c, user["id"], endpoint[:1000])


@router.post("/api/push/subscribe")
def push_subscribe(body: PushSubscriptionIn, request: Request):
    user = current_user(request)
    if not push_configured():
        raise HTTPException(503, "Push isn't set up on the server yet. An administrator needs to add VAPID keys.")
    if not push_endpoint_allowed(body.endpoint):
        raise HTTPException(400, "That push service isn't on the allowed list (see PLANTS_PUSH_HOSTS in the readme)")
    agent = request.headers.get("user-agent", "")[:200]
    with db() as c:
        existing = c.execute("SELECT id FROM push_subscriptions WHERE endpoint=?", (body.endpoint,)).fetchone()
        if existing:
            c.execute(
                "UPDATE push_subscriptions SET user_id=?, p256dh=?, auth=?, user_agent=?, last_error='' WHERE id=?",
                (user["id"], body.keys.p256dh, body.keys.auth, agent, existing["id"]),
            )
        else:
            count = c.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id=?", (user["id"],)).fetchone()[0]
            if count >= PUSH_MAX_PER_USER:
                c.execute(
                    "DELETE FROM push_subscriptions WHERE id IN (SELECT id FROM push_subscriptions WHERE user_id=? "
                    "ORDER BY COALESCE(last_success_at, created_at) LIMIT ?)",
                    (user["id"], count - PUSH_MAX_PER_USER + 1),
                )
            c.execute(
                "INSERT INTO push_subscriptions(user_id,endpoint,p256dh,auth,user_agent,created_at) VALUES(?,?,?,?,?,?)",
                (user["id"], body.endpoint, body.keys.p256dh, body.keys.auth, agent, now_iso()),
            )
        return push_status(c, user["id"], body.endpoint)


@router.post("/api/push/unsubscribe")
def push_unsubscribe(body: PushEndpointIn, request: Request):
    user = current_user(request)
    with db() as c:
        c.execute("DELETE FROM push_subscriptions WHERE user_id=? AND endpoint=?", (user["id"], body.endpoint))
        return push_status(c, user["id"])


@router.post("/api/push/test")
def push_test(body: PushEndpointIn, request: Request):
    user = current_user(request)
    if not push_configured():
        raise HTTPException(503, "Push isn't set up on the server yet")
    with db() as c:
        rows = c.execute(
            "SELECT * FROM push_subscriptions WHERE user_id=? AND endpoint=?", (user["id"], body.endpoint)
        ).fetchall()
        if not rows:
            raise HTTPException(404, "This device isn't subscribed. Turn push on first.")
        name = get_setting(c, "app_name", "Your Plants")
        result = push_to_rows(c, rows, {"title": f"{name}: test notification",
                                        "body": "Push is working. Care reminders will show up here.",
                                        "tag": "plants-test", "url": "/#/"})
    if result["removed"]:
        raise HTTPException(410, "This browser's subscription has expired. Turn push off and on again.")
    if result["failed"]:
        raise HTTPException(502, "The push service didn't accept the message. Check the server's VAPID keys.")
    return {"ok": True}
