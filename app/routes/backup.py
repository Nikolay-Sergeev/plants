from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.auth import current_user
from app.services.backup import export_backup, restore_backup

router = APIRouter()


@router.get("/api/export")
def export_data(request: Request):
    current_user(request, True)
    return export_backup()


@router.post("/api/import")
async def import_data(request: Request):
    user = current_user(request, True)
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(400, "That file isn't a Plants backup")
    await run_in_threadpool(restore_backup, data)
    return {"ok": True, "signed_out": True, "by": user["username"]}
