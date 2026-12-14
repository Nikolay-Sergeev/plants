from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.auth import current_user
from app.database import db, now_iso
from app.schedule import today
from app.schemas import PLANT_NAME_LIMIT, PlantIn
from app.services.care import get_plant_row, plant_dict
from app.services.photos import unlink_photo
from app.services.plants import create_plant, patch_plant, plants_list, task_created_at

router = APIRouter()


@router.get("/api/plants")
def list_plants(request: Request, archived: bool = False):
    current_user(request)
    with db() as c:
        return plants_list(c, archived)


@router.get("/api/plants/{plant_id}")
def get_plant(plant_id: int, request: Request):
    current_user(request)
    with db() as c:
        return plant_dict(c, get_plant_row(c, plant_id))


@router.post("/api/plants", status_code=201)
def add_plant(body: PlantIn, request: Request):
    user = current_user(request)
    with db() as c:
        pid = create_plant(c, body, user["id"])
        return plant_dict(c, get_plant_row(c, pid))


@router.put("/api/plants/{plant_id}")
def update_plant(plant_id: int, body: PlantIn, request: Request):
    current_user(request)
    with db() as c:
        patch_plant(c, plant_id, body)
        return plant_dict(c, get_plant_row(c, plant_id))


class PlantArchiveIn(BaseModel):
    archived: bool


@router.put("/api/plants/{plant_id}/archive")
def set_plant_archived(plant_id: int, body: PlantArchiveIn, request: Request):
    current_user(request)
    with db(write=True) as c:
        row = get_plant_row(c, plant_id)
        if bool(row["archived_on"]) != body.archived:
            archived_on = today().isoformat() if body.archived else None
            c.execute("UPDATE plants SET archived_on=?, updated_at=? WHERE id=?", (archived_on, now_iso(), plant_id))
            row = get_plant_row(c, plant_id)
        return plant_dict(c, row)


@router.delete("/api/plants/{plant_id}")
def delete_plant(plant_id: int, request: Request):
    current_user(request)
    with db() as c:
        row = get_plant_row(c, plant_id)
        names = [row["photo"]] + [r[0] for r in c.execute("SELECT photo FROM events WHERE plant_id=?", (plant_id,))]
        c.execute("DELETE FROM plants WHERE id=?", (plant_id,))
    for name in names:
        unlink_photo(name)
    return {"ok": True}


@router.post("/api/plants/{plant_id}/duplicate", status_code=201)
def duplicate_plant(plant_id: int, request: Request):
    user = current_user(request)
    with db(write=True) as c:
        row = get_plant_row(c, plant_id, require_active=True)
        stamp = now_iso()
        suffix = " (copy)"
        name = row["name"][:PLANT_NAME_LIMIT - len(suffix)].rstrip() + suffix
        pid = c.execute(
            """INSERT INTO plants(name,species,room_id,acquired,pot_size,pot_material,light,notes,info,
            care_source,outdoor,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                name, row["species"], row["room_id"], row["acquired"], row["pot_size"],
                row["pot_material"], row["light"], row["notes"], row["info"], row["care_source"], row["outdoor"],
                user["id"], stamp, stamp,
            ),
        ).lastrowid
        for t in c.execute("SELECT * FROM tasks WHERE plant_id=?", (plant_id,)).fetchall():
            c.execute(
                """INSERT INTO tasks(plant_id,kind,label,interval_days,winter_interval_days,created_at)
                VALUES(?,?,?,?,?,?)""",
                (pid, t["kind"], t["label"], t["interval_days"], t["winter_interval_days"], task_created_at()),
            )
        return plant_dict(c, get_plant_row(c, pid))
