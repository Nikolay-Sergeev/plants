from __future__ import annotations

from fastapi import APIRouter, Request

from app.auth import current_user
from app.database import db
from app.schedule import today
from app.schemas import BatchIn, CareIn, SnoozeIn, TaskIn
from app.services.care import (
    apply_care,
    care_endpoint,
    due_items,
    get_plant_row,
    get_task_row,
    plant_dict,
    snooze_plant,
    unsnooze_task,
)
from app.services.plants import create_task

router = APIRouter()


@router.post("/api/plants/{plant_id}/tasks", status_code=201)
def add_task(plant_id: int, body: TaskIn, request: Request):
    user = current_user(request)
    return create_task(plant_id, body, user["id"])


@router.put("/api/tasks/{task_id}")
def update_task(task_id: int, body: TaskIn, request: Request):
    current_user(request)
    with db(write=True) as c:
        task = get_task_row(c, task_id)
        c.execute(
            "UPDATE tasks SET kind=?, label=?, interval_days=?, winter_interval_days=? WHERE id=?",
            (body.kind, body.label.strip(), body.interval_days, body.winter_interval_days, task_id),
        )
        return plant_dict(c, get_plant_row(c, task["plant_id"]))


@router.delete("/api/tasks/{task_id}")
def delete_task(task_id: int, request: Request):
    current_user(request)
    with db(write=True) as c:
        task = get_task_row(c, task_id)
        c.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        return plant_dict(c, get_plant_row(c, task["plant_id"]))


@router.post("/api/tasks/{task_id}/done")
def task_done(task_id: int, body: CareIn, request: Request):
    return care_endpoint(task_id, "done", body, current_user(request)["id"])


@router.post("/api/tasks/{task_id}/skip")
def task_skip(task_id: int, body: CareIn, request: Request):
    return care_endpoint(task_id, "skip", body, current_user(request)["id"])


@router.post("/api/tasks/{task_id}/snooze")
def task_snooze(task_id: int, body: CareIn, request: Request):
    return care_endpoint(task_id, "snooze", body, current_user(request)["id"])


@router.post("/api/plants/{plant_id}/snooze")
def plant_snooze(plant_id: int, body: SnoozeIn, request: Request):
    user = current_user(request)
    with db(write=True) as c:
        n = snooze_plant(c, plant_id, body.days, user["id"])
        return {"count": n, "plant": plant_dict(c, get_plant_row(c, plant_id))}


@router.post("/api/tasks/{task_id}/unsnooze")
def task_unsnooze(task_id: int, request: Request):
    current_user(request)
    with db(write=True) as c:
        return unsnooze_task(c, task_id)


@router.post("/api/care/batch")
def batch_care(body: BatchIn, request: Request):
    user = current_user(request)
    with db(write=True) as c:
        tasks = [get_task_row(c, tid) for tid in dict.fromkeys(body.task_ids)]
        for task in tasks:
            apply_care(c, task, body.action, user["id"], when=body.date, days=body.days, note=body.note)
    return {"ok": True, "count": len(tasks)}


@router.get("/api/due")
def list_due(request: Request, days: int = 7):
    current_user(request)
    with db() as c:
        return {"today": today().isoformat(), "items": due_items(c, max(0, min(days, 60)))}
