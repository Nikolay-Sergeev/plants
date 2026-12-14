from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException

from app.database import db, now_iso
from app.schemas import PlantIn, PlantPatch, TaskIn
from app.services.care import apply_care, get_plant_row, plant_dict, season_config
from app.services.rooms import resolve_room


def task_created_at() -> str:
    # Scheduling uses the local date prefix. Reminders also need the time to distinguish reused IDs.
    return datetime.now().astimezone().isoformat(timespec="microseconds")


def insert_tasks(c, plant_id: int, tasks: list[TaskIn]) -> None:
    for t in tasks:
        c.execute(
            """INSERT INTO tasks(plant_id,kind,label,interval_days,winter_interval_days,created_at)
            VALUES(?,?,?,?,?,?)""",
            (plant_id, t.kind, t.label.strip(), t.interval_days, t.winter_interval_days, task_created_at()),
        )


def seed_last_done(c, plant_id: int, tasks: list[TaskIn], user_id: int, via: str = "") -> None:
    rows = c.execute("SELECT * FROM tasks WHERE plant_id=? ORDER BY id", (plant_id,)).fetchall()
    for row, t in zip(rows[-len(tasks):] if tasks else [], tasks):
        if t.last_done:
            apply_care(c, row, "done", user_id, when=t.last_done, note="Logged when the plant was added", via=via)


def create_plant(c, body: PlantIn, user_id: int, via: str = "") -> int:
    stamp = now_iso()
    room_id = resolve_room(c, body.room_id, body.room)
    pid = c.execute(
        """INSERT INTO plants(name,species,room_id,acquired,pot_size,pot_material,light,notes,info,
        care_source,outdoor,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            body.name.strip(), body.species.strip(), room_id, body.acquired, body.pot_size.strip(),
            body.pot_material.strip(), body.light.strip(), body.notes.strip(), body.info.strip(), body.care_source,
            int(body.outdoor), user_id, stamp, stamp,
        ),
    ).lastrowid
    tasks = body.tasks if body.tasks is not None else [TaskIn(kind="water", interval_days=7)]
    insert_tasks(c, pid, tasks)
    seed_last_done(c, pid, tasks, user_id, via)
    return pid


def patch_plant(c, plant_id: int, body: PlantPatch | PlantIn) -> None:
    row = get_plant_row(c, plant_id)
    data = body.model_dump(exclude_unset=True)
    fields = {}
    for key in ("name", "species", "acquired", "pot_size", "pot_material", "light", "notes", "info", "care_source"):
        if key in data:
            val = data[key]
            fields[key] = val.strip() if isinstance(val, str) else val
    if "outdoor" in data and data["outdoor"] is not None:
        fields["outdoor"] = int(data["outdoor"])
    if "room" in data or "room_id" in data:
        if data.get("room") is not None and not data["room"].strip() and "room_id" not in data:
            fields["room_id"] = None
        else:
            fields["room_id"] = resolve_room(c, data.get("room_id"), data.get("room"))
    if fields.get("name") == "":
        raise HTTPException(400, "Name is required")
    if fields:
        fields["updated_at"] = now_iso()
        cols = ",".join(f"{k}=?" for k in fields)
        c.execute(f"UPDATE plants SET {cols} WHERE id=?", (*fields.values(), row["id"]))


def plants_list(c, archived: bool) -> list[dict[str, Any]]:
    season = season_config(c)
    rows = c.execute(
        "SELECT * FROM plants WHERE (archived_on IS NOT NULL)=? ORDER BY archived_on DESC, name COLLATE NOCASE",
        (archived,),
    )
    return [plant_dict(c, row, season) for row in rows]


def create_task(plant_id: int, body: TaskIn, user_id: int, via: str = ""):
    with db(write=True) as c:
        get_plant_row(c, plant_id, require_active=True)
        insert_tasks(c, plant_id, [body])
        seed_last_done(c, plant_id, [body], user_id, via=via)
        return plant_dict(c, get_plant_row(c, plant_id))
