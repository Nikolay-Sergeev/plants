from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException

from app.config import TASK_LABELS
from app.database import db, get_setting, now_iso
from app.schedule import iso_date, task_status, today
from app.schemas import CareIn
from app.services.links import with_quick_links


def winter_months(c) -> set[int]:
    raw = get_setting(c, "winter_months", "11,12,1,2")
    out = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit() and 1 <= int(part) <= 12:
            out.add(int(part))
    return out


def season_config(c) -> dict[str, Any]:
    try:
        mult = float(get_setting(c, "winter_multiplier", "1") or 1)
    except ValueError:
        mult = 1.0
    return {"months": winter_months(c), "multiplier": mult}


def task_dict(task, season) -> dict[str, Any]:
    kind = task["kind"]
    return {
        "id": task["id"],
        "plant_id": task["plant_id"],
        "kind": kind,
        "label": task["label"] or TASK_LABELS.get(kind, "Care"),
        "custom_label": task["label"],
        "interval_days": task["interval_days"],
        "winter_interval_days": task["winter_interval_days"],
        "last_done": task["last_done"],
        "snoozed_until": task["snoozed_until"],
        **task_status(task, season),
    }


def display_user(c, user_id) -> str:
    if user_id is None:
        return ""
    row = c.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
    return row[0] if row else "Former user"


def plant_dict(c, row, season=None) -> dict[str, Any]:
    season = season or season_config(c)
    room = (
        c.execute("SELECT name FROM rooms WHERE id=?", (row["room_id"],)).fetchone()
        if row["room_id"]
        else None
    )
    tasks = [
        task_dict(t, season)
        for t in c.execute("SELECT * FROM tasks WHERE plant_id=? ORDER BY id", (row["id"],))
    ]
    tasks.sort(key=lambda t: (t["days"], t["id"]))
    archived_on = row["archived_on"]
    if not archived_on:
        with_quick_links(c, tasks)
    return {
        "id": row["id"],
        "name": row["name"],
        "species": row["species"],
        "room_id": row["room_id"],
        "room": room[0] if room else "",
        "acquired": row["acquired"],
        "pot_size": row["pot_size"],
        "pot_material": row["pot_material"],
        "light": row["light"],
        "notes": row["notes"],
        "info": row["info"],
        "care_source": row["care_source"],
        "outdoor": bool(row["outdoor"]),
        "archived_on": archived_on,
        "photo": f"/api/photos/{row['photo']}" if row["photo"] else None,
        "added_by": display_user(c, row["created_by"]) or "System",
        "tasks": tasks,
        "next": tasks[0] if tasks and not archived_on else None,
    }


def get_plant_row(c, plant_id: int, *, require_active: bool = False):
    row = c.execute("SELECT * FROM plants WHERE id=?", (plant_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Plant not found")
    if require_active and row["archived_on"]:
        raise HTTPException(409, "This plant is in the graveyard. Restore it to resume care.")
    return row


def get_task_row(c, task_id: int):
    row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Task not found")
    get_plant_row(c, row["plant_id"], require_active=True)
    return row


def recompute_task(c, task_id: int) -> None:
    """Rebuild last_done/cycle_start from the log, e.g. after an entry is deleted."""
    done = c.execute(
        "SELECT MAX(date) FROM events WHERE task_id=? AND action='done'", (task_id,)
    ).fetchone()[0]
    skipped = c.execute(
        "SELECT MAX(date) FROM events WHERE task_id=? AND action='skip'", (task_id,)
    ).fetchone()[0]
    start = max([d for d in (done, skipped) if d], default=None)
    c.execute("UPDATE tasks SET last_done=?, cycle_start=? WHERE id=?", (done, start, task_id))


def log_event(c, plant_id, task_id, kind, action, when, note, user_id, via="", photo=None) -> int:
    return c.execute(
        """INSERT INTO events(plant_id,task_id,kind,action,date,note,photo,user_id,via,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (plant_id, task_id, kind, action, when, note or "", photo, user_id, via, now_iso()),
    ).lastrowid


def apply_care(c, task, action: str, user_id: int, when: str | None = None, days: int | None = None,
               note: str = "", via: str = "") -> None:
    on = today()
    if action in ("done", "skip"):
        d = iso_date(when) if when else on
        if d is None:
            raise HTTPException(400, "Dates must be YYYY-MM-DD")
        if d > on:
            raise HTTPException(400, "Care can't be logged in the future")
        log_event(c, task["plant_id"], task["id"], task["kind"], action, d.isoformat(), note, user_id, via)
        recompute_task(c, task["id"])
        c.execute("UPDATE tasks SET snoozed_until=NULL WHERE id=?", (task["id"],))
    elif action == "snooze":
        if not days or days < 1 or days > 365:
            raise HTTPException(400, "Snooze between 1 and 365 days")
        until = (on + timedelta(days=days)).isoformat()
        c.execute("UPDATE tasks SET snoozed_until=? WHERE id=?", (until, task["id"]))
        log_event(c, task["plant_id"], task["id"], task["kind"], "snooze", on.isoformat(),
                  note or f"Snoozed {days} day{'s' if days != 1 else ''}", user_id, via)
    else:
        raise HTTPException(400, "Unknown action")
    c.execute("UPDATE plants SET updated_at=? WHERE id=?", (now_iso(), task["plant_id"]))


def care_endpoint(task_id: int, action: str, body: CareIn, user_id: int, via: str = ""):
    with db(write=True) as c:
        task = get_task_row(c, task_id)
        apply_care(c, task, action, user_id, when=body.date, days=body.days, note=body.note, via=via)
        return plant_dict(c, get_plant_row(c, task["plant_id"]))


def snooze_plant(c, plant_id: int, days: int, user_id: int | None, via: str = "") -> int:
    """Snooze everything on a plant that's due today or overdue. Returns how many tasks moved."""
    get_plant_row(c, plant_id, require_active=True)
    season = season_config(c)
    tasks = c.execute("SELECT * FROM tasks WHERE plant_id=?", (plant_id,)).fetchall()
    due = [t for t in tasks if task_status(t, season)["days"] <= 0]
    if not due:
        raise HTTPException(400, "Nothing is due on this plant right now")
    for t in due:
        apply_care(c, t, "snooze", user_id, days=days, note="", via=via)
    return len(due)


def unsnooze_task(c, task_id: int) -> dict[str, Any]:
    task = get_task_row(c, task_id)
    c.execute("UPDATE tasks SET snoozed_until=NULL WHERE id=?", (task_id,))
    return plant_dict(c, get_plant_row(c, task["plant_id"]))


def due_items(c, horizon: int = 7, *, for_notifications: bool = False) -> list[dict[str, Any]]:
    season = season_config(c)
    items = []
    for p in c.execute("SELECT * FROM plants WHERE archived_on IS NULL ORDER BY name COLLATE NOCASE").fetchall():
        room = c.execute("SELECT name FROM rooms WHERE id=?", (p["room_id"],)).fetchone() if p["room_id"] else None
        for t in c.execute("SELECT * FROM tasks WHERE plant_id=?", (p["id"],)):
            td = task_dict(t, season)
            if td["days"] <= horizon:
                items.append(
                    {
                        **td,
                        **({"task_created_at": t["created_at"]} if for_notifications else {}),
                        "task_id": td["id"],
                        "plant_name": p["name"],
                        "species": p["species"],
                        "room": room[0] if room else "",
                        "room_id": p["room_id"],
                        "outdoor": bool(p["outdoor"]),
                        "photo": f"/api/photos/{p['photo']}" if p["photo"] else None,
                    }
                )
    items.sort(key=lambda i: (i["days"], i["room"].lower(), i["plant_name"].lower()))
    with_quick_links(c, items, "task_id")
    return items
