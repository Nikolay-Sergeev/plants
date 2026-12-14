from __future__ import annotations

from typing import Any

from fastapi import HTTPException, UploadFile

from app.config import TASK_LABELS
from app.database import db, now_iso
from app.schedule import iso_date, today
from app.schemas import check_date
from app.services.care import display_user, get_plant_row, log_event
from app.services.photos import save_photo, unlink_photo


def event_label(kind: str) -> str:
    return TASK_LABELS.get(kind, kind.capitalize())


def event_dict(c, row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "plant_id": row["plant_id"],
        "task_id": row["task_id"],
        "kind": row["kind"],
        "label": event_label(row["kind"]),
        "action": row["action"],
        "date": row["date"],
        "note": row["note"],
        "photo": f"/api/photos/{row['photo']}" if row["photo"] else None,
        "user": display_user(c, row["user_id"]),
        "via": row["via"],
        "created_at": row["created_at"],
    }


async def add_timeline_entry(plant_id: int, user_id: int, note: str, when: str | None,
                             photo: UploadFile | None, main: bool, via: str = "") -> dict[str, Any]:
    note = (note or "").strip()[:1000]
    try:
        when = check_date(when) or today().isoformat()
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if iso_date(when) > today():
        raise HTTPException(400, "Entries can't be dated in the future")
    stored = await save_photo(photo) if photo is not None and photo.filename else None
    if not stored and not note:
        raise HTTPException(400, "Add a photo or a note")
    with db() as c:
        try:
            row = get_plant_row(c, plant_id)
        except HTTPException:
            unlink_photo(stored)
            raise
        eid = log_event(c, plant_id, None, "", "photo" if stored else "note", when, note, user_id, via, stored)
        if stored and (main or not row["photo"]):
            c.execute("UPDATE plants SET photo=?, updated_at=? WHERE id=?", (stored, now_iso(), plant_id))
        return event_dict(c, c.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())
