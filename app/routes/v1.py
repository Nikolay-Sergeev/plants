from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse

from app.auth import current_user, token_auth
from app.database import db, feature_on
from app.library import LIBRARY, care_suggestion
from app.library import SOURCE as LIBRARY_SOURCE
from app.schedule import today
from app.schemas import CareIn, PlantIn, PlantPatch, SnoozeIn, TaskIn
from app.services.care import (
    care_endpoint,
    due_items,
    get_plant_row,
    get_task_row,
    plant_dict,
    snooze_plant,
    unsnooze_task,
)
from app.services.journal import add_timeline_entry
from app.services.links import quick_links_for
from app.services.plants import create_plant, create_task, patch_plant, plants_list
from app.services.rooms import rooms_list

router = APIRouter()


@router.get("/api/v1/plants", tags=["v1"], summary="List plants with their care tasks and next due dates")
def v1_plants(request: Request, archived: bool = False):
    token_auth(request)
    with db() as c:
        return plants_list(c, archived)


@router.get("/api/v1/plants/{plant_id}", tags=["v1"], summary="Get one plant")
def v1_plant(plant_id: int, request: Request):
    token_auth(request)
    with db() as c:
        return plant_dict(c, get_plant_row(c, plant_id))


@router.post("/api/v1/plants", tags=["v1"], status_code=201,
          summary="Add a plant (name, species, room, care notes, and task intervals)")
def v1_add_plant(body: PlantIn, request: Request):
    token, user = token_auth(request)
    with db() as c:
        pid = create_plant(c, body, user["id"], via=token["name"])
        return plant_dict(c, get_plant_row(c, pid))


@router.patch("/api/v1/plants/{plant_id}", tags=["v1"], summary="Update some fields of a plant")
def v1_patch_plant(plant_id: int, body: PlantPatch, request: Request):
    token_auth(request)
    with db() as c:
        patch_plant(c, plant_id, body)
        return plant_dict(c, get_plant_row(c, plant_id))


@router.post("/api/v1/plants/{plant_id}/tasks", tags=["v1"], status_code=201, summary="Add a care task to a plant")
def v1_add_task(plant_id: int, body: TaskIn, request: Request):
    token, user = token_auth(request)
    return create_task(plant_id, body, user["id"], via=token["name"])


@router.get("/api/v1/due", tags=["v1"], summary="Care that is overdue, due today, or due within N days")
def v1_due(request: Request, days: int = 7):
    token_auth(request)
    with db() as c:
        return {"today": today().isoformat(), "items": due_items(c, max(0, min(days, 60)))}


@router.post("/api/v1/tasks/{task_id}/unsnooze", tags=["v1"], summary="Clear a snooze so the task is due on its normal date")
def v1_unsnooze(task_id: int, request: Request):
    token_auth(request)
    with db(write=True) as c:
        return unsnooze_task(c, task_id)


@router.post("/api/v1/tasks/{task_id}/{action}", tags=["v1"], summary="Log care: done, skip, or snooze")
def v1_care(task_id: int, action: Literal["done", "skip", "snooze"], body: CareIn, request: Request):
    token, user = token_auth(request)
    return care_endpoint(task_id, action, body, user["id"], via=token["name"])


@router.post("/api/v1/plants/{plant_id}/snooze", tags=["v1"],
          summary="Snooze everything due on a plant for N days")
def v1_plant_snooze(plant_id: int, body: SnoozeIn, request: Request):
    token, user = token_auth(request)
    with db(write=True) as c:
        n = snooze_plant(c, plant_id, body.days, user["id"], via=token["name"])
        return {"count": n, "plant": plant_dict(c, get_plant_row(c, plant_id))}


@router.get("/api/v1/tasks/{task_id}/quick-links", tags=["v1"],
         summary="One-tap links for a task, safe to put in a text message (no token in the URL)")
def v1_quick_links(task_id: int, request: Request):
    token_auth(request)
    with db() as c:
        get_task_row(c, task_id)
        if not feature_on(c, "quick_links"):
            raise HTTPException(404, "Quick links are turned off in Settings")
        return quick_links_for(c, task_id)


@router.get("/api/v1/care-suggestion", tags=["v1"],
         summary="Suggested starting care intervals for a species, from the starter library or its plant group")
def v1_care_suggestion(request: Request, species: str = "", genus: str = "", family: str = ""):
    token_auth(request)
    return {"care": care_suggestion(species, genus, family)}


@router.post("/api/v1/plants/{plant_id}/photos", tags=["v1"], status_code=201,
          summary="Add a photo and/or note to a plant's timeline")
async def v1_add_photo(
    plant_id: int,
    request: Request,
    note: str = Form(default=""),
    date: str = Form(default=""),
    main: bool = Form(default=False),
    photo: UploadFile | None = File(default=None),
):
    token, user = token_auth(request)
    return await add_timeline_entry(plant_id, user["id"], note, date, photo, main, via=token["name"])


@router.get("/api/v1/rooms", tags=["v1"], summary="List rooms")
def v1_rooms(request: Request):
    token_auth(request)
    with db() as c:
        return rooms_list(c)


@router.get("/api/v1/library", tags=["v1"], summary="Starter library of common houseplants")
def v1_library(request: Request):
    token_auth(request)
    return {"source": LIBRARY_SOURCE, "plants": LIBRARY}


def v1_openapi(request: Request) -> dict[str, Any]:
    routes = [r for r in request.app.routes if getattr(r, "path", "").startswith("/api/v1/")]
    schema = get_openapi(title="Plants API", version=request.app.version, routes=routes,
                         description="Authenticate with `Authorization: Bearer <token>`. Create tokens in Settings.")
    schema.setdefault("components", {})["securitySchemes"] = {"bearer": {"type": "http", "scheme": "bearer"}}
    schema["security"] = [{"bearer": []}]
    return schema


def require_docs_access(request: Request) -> None:
    """API docs and schema need a signed-in session or a valid API token."""
    if request.headers.get("authorization", "").lower().startswith("bearer "):
        token_auth(request)
        return
    current_user(request)


@router.get("/api/openapi.json", include_in_schema=False)
def openapi_json(request: Request):
    require_docs_access(request)
    return JSONResponse(v1_openapi(request))


@router.get("/api/docs", include_in_schema=False)
def api_docs(request: Request):
    require_docs_access(request)
    return get_swagger_ui_html(openapi_url="/api/openapi.json", title="Plants API")
