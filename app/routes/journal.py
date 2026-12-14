from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from app.auth import current_user
from app.config import PHOTO_TYPES
from app.database import db
from app.services.care import get_plant_row, plant_dict, recompute_task
from app.services.journal import add_timeline_entry, event_dict, event_label
from app.services.photos import photo_path, unlink_photo

router = APIRouter()


@router.get("/api/journal")
def list_journal(
    request: Request,
    limit: int = Query(default=30, ge=1, le=100),
    before_date: date | None = None,
    before_id: int | None = Query(default=None, le=2**63 - 1, ge=-(2**63)),
):
    current_user(request)
    if (before_date is None) != (before_id is None):
        raise HTTPException(400, "Both journal cursor fields are required")
    sql = """
        SELECT e.id, e.plant_id, e.date, e.kind, e.action, e.note, e.photo,
               p.name AS plant_name, p.photo AS plant_photo, t.label AS task_label
        FROM events e JOIN plants p ON p.id = e.plant_id
        LEFT JOIN tasks t ON t.id = e.task_id
    """
    params = []
    if before_date is not None:
        sql += " WHERE (e.date, e.id) < (?, ?)"
        params.extend([before_date.isoformat(), before_id])
    with db() as c:
        rows = c.execute(sql + " ORDER BY e.date DESC, e.id DESC LIMIT ?", (*params, limit + 1)).fetchall()
    items = []
    for row in rows[:limit]:
        item = dict(row)
        item["label"] = item.pop("task_label") or event_label(item["kind"])
        for field in ("photo", "plant_photo"):
            if item[field]:
                item[field] = f"/api/photos/{item[field]}"
        items.append(item)
    next_cursor = None
    if len(rows) > limit:
        last = items[-1]
        next_cursor = {"before_date": last["date"], "before_id": last["id"]}
    return {"items": items, "next_cursor": next_cursor}


@router.get("/api/plants/{plant_id}/events")
def list_events(plant_id: int, request: Request):
    current_user(request)
    with db() as c:
        get_plant_row(c, plant_id)
        return [
            event_dict(c, r)
            for r in c.execute(
                "SELECT * FROM events WHERE plant_id=? ORDER BY date DESC, id DESC LIMIT 500", (plant_id,)
            )
        ]


@router.post("/api/plants/{plant_id}/events", status_code=201)
async def add_event(
    plant_id: int,
    request: Request,
    note: str = Form(default=""),
    date: str = Form(default=""),
    main: bool = Form(default=False),
    photo: UploadFile | None = File(default=None),
):
    user = current_user(request)
    return await add_timeline_entry(plant_id, user["id"], note, date, photo, main)


@router.post("/api/plants/{plant_id}/main-photo")
def set_main_photo(plant_id: int, request: Request, event_id: int):
    current_user(request)
    with db() as c:
        get_plant_row(c, plant_id)
        ev = c.execute("SELECT photo FROM events WHERE id=? AND plant_id=?", (event_id, plant_id)).fetchone()
        if not ev or not ev["photo"]:
            raise HTTPException(404, "Photo not found")
        c.execute("UPDATE plants SET photo=? WHERE id=?", (ev["photo"], plant_id))
        return plant_dict(c, get_plant_row(c, plant_id))


@router.delete("/api/events/{event_id}")
def delete_event(event_id: int, request: Request):
    user = current_user(request)
    with db() as c:
        ev = c.execute("SELECT * FROM events WHERE id=?", (event_id,)).fetchone()
        if not ev:
            raise HTTPException(404, "Entry not found")
        if not user["is_admin"] and ev["user_id"] != user["id"]:
            raise HTTPException(403, "Only the person who logged this entry or an administrator can delete it")
        c.execute("DELETE FROM events WHERE id=?", (event_id,))
        if ev["task_id"]:
            recompute_task(c, ev["task_id"])
        photo = ev["photo"]
        if photo:
            plant = c.execute("SELECT photo FROM plants WHERE id=?", (ev["plant_id"],)).fetchone()
            if plant and plant["photo"] == photo:
                nxt = c.execute(
                    "SELECT photo FROM events WHERE plant_id=? AND photo IS NOT NULL ORDER BY date DESC, id DESC LIMIT 1",
                    (ev["plant_id"],),
                ).fetchone()
                c.execute("UPDATE plants SET photo=? WHERE id=?", (nxt[0] if nxt else None, ev["plant_id"]))
            still_used = c.execute("SELECT 1 FROM plants WHERE photo=?", (photo,)).fetchone()
    if photo and not still_used:
        unlink_photo(photo)
    return {"ok": True}


@router.get("/api/photos/{name}")
def get_photo(name: str, request: Request):
    current_user(request)
    path = photo_path(name)
    if not path.is_file():
        raise HTTPException(404, "Photo is missing")
    media = {v: k for k, v in PHOTO_TYPES.items()}[path.suffix]
    return FileResponse(path, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
