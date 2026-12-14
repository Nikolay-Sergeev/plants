from __future__ import annotations

import base64

from fastapi import APIRouter, HTTPException, Request

from app import config
from app.auth import current_user
from app.config import STORED_NAME_RE
from app.database import db, now_iso

router = APIRouter()
BACKUP_TABLES = ("settings", "users", "api_tokens", "rooms", "plants", "tasks", "events")
BACKUP_DELETE_ORDER = ("push_subscriptions", "events", "tasks", "plants", "rooms", "api_tokens", "sessions", "users", "settings")


@router.get("/api/export")
def export_data(request: Request):
    current_user(request, True)
    with db() as c:
        tables = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t}")] for t in BACKUP_TABLES}
    tables["settings"] = [r for r in tables["settings"] if r["key"] not in ("notify_state", "push_state")]
    names = {r["photo"] for r in tables["plants"] if r["photo"]} | {r["photo"] for r in tables["events"] if r["photo"]}
    files = {}
    for name in names:
        if STORED_NAME_RE.fullmatch(name or "") and (config.PHOTOS_DIR / name).is_file():
            files[name] = base64.b64encode((config.PHOTOS_DIR / name).read_bytes()).decode("ascii")
    return {"app": "plants", "version": 1, "exported_at": now_iso(), "tables": tables, "photos": files}


@router.post("/api/import")
async def import_data(request: Request):
    user = current_user(request, True)
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(400, "That file isn't a Plants backup")
    if not isinstance(data, dict) or data.get("app") != "plants" or not isinstance(data.get("tables"), dict):
        raise HTTPException(400, "That file isn't a Plants backup")
    tables = data["tables"]
    if not any(u.get("is_admin") and u.get("active", 1) for u in tables.get("users", [])):
        raise HTTPException(400, "Backup has no active administrator; refusing to lock you out")
    photos = data.get("photos") or {}
    with db() as c:
        cols = {t: {r[1] for r in c.execute(f"PRAGMA table_info({t})")} for t in BACKUP_TABLES}
        for t in BACKUP_DELETE_ORDER:
            c.execute(f"DELETE FROM {t}")
        for t in BACKUP_TABLES:
            for row in tables.get(t, []):
                keys = [k for k in row if k in cols[t]]
                if keys:
                    c.execute(
                        f"INSERT INTO {t}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                        [row[k] for k in keys],
                    )
    for name, b64 in photos.items():
        if STORED_NAME_RE.fullmatch(name):
            (config.PHOTOS_DIR / name).write_bytes(base64.b64decode(b64))
    return {"ok": True, "signed_out": True, "by": user["username"]}
