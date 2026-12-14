from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from app.auth import current_user
from app.services.backup import export_backup, photo_audit, restore_backup, verify_backup
from app.services.snapshots import enabled, snapshots

router = APIRouter()


@router.get("/api/export")
def export_data(request: Request):
    current_user(request, True)
    data = export_backup()
    verify_backup(data)
    return data


@router.post("/api/import")
async def import_data(request: Request):
    user = current_user(request, True)
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(400, "That file isn't a Plants backup")
    await run_in_threadpool(restore_backup, data)
    return {"ok": True, "signed_out": True, "by": user["username"]}


@router.get("/api/backup/status")
def backup_status(request: Request):
    current_user(request, True)
    copies = snapshots()
    return {"enabled": enabled(), "latest": copies[-1].stem[7:] if copies else None, "count": len(copies)}


@router.get("/api/backup/photos")
def check_photos(request: Request):
    current_user(request, True)
    return photo_audit()
