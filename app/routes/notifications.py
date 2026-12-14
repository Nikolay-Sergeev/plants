from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.auth import current_user
from app.database import db, get_setting, set_setting
from app.services.notifications import NOTIFY_DEFAULTS, send_notification

router = APIRouter()


class NotificationSettingsIn(BaseModel):
    notify_urls: str = Field(default="", max_length=2000)
    notify_mode: Literal["digest", "each"] = "digest"
    notify_hour: int = Field(default=8, ge=0, le=23)
    quiet_start: int = Field(default=21, ge=0, le=23)
    quiet_end: int = Field(default=8, ge=0, le=23)
    overdue_repeat_days: int = Field(default=2, ge=0, le=30)
    public_url: str = Field(default="", max_length=300)

    @field_validator("public_url")
    @classmethod
    def _url(cls, v):
        v = (v or "").strip()
        if v and not re.match(r"^https?://", v, re.I):
            raise ValueError("App address must start with http:// or https://")
        return v


def notify_settings(c) -> dict[str, Any]:
    cfg = {k: get_setting(c, k, v) for k, v in NOTIFY_DEFAULTS.items()}
    for k in ("notify_hour", "quiet_start", "quiet_end", "overdue_repeat_days"):
        cfg[k] = int(cfg[k])
    return cfg


@router.get("/api/notifications")
def get_notifications(request: Request):
    current_user(request, True)
    with db() as c:
        return notify_settings(c)


@router.put("/api/notifications")
def put_notifications(body: NotificationSettingsIn, request: Request):
    current_user(request, True)
    urls = body.notify_urls.strip()
    if any("://" not in u for u in urls.split()):
        raise HTTPException(400, "Each notification URL needs a scheme, like ntfy:// or pover://")
    with db() as c:
        data = body.model_dump()
        data["notify_urls"] = urls
        for k, v in data.items():
            set_setting(c, k, str(v))
        return notify_settings(c)


@router.post("/api/notifications/test")
def test_notification(request: Request):
    current_user(request, True)
    with db() as c:
        urls = get_setting(c, "notify_urls")
        name = get_setting(c, "app_name", "Your Plants")
    if not urls.strip():
        raise HTTPException(400, "Add at least one notification URL first")
    ok, detail = send_notification(urls, f"{name}: test notification", "Notifications are working. Care reminders will arrive here.")
    if not ok:
        raise HTTPException(502, detail or "Notification delivery failed")
    return {"ok": True}
