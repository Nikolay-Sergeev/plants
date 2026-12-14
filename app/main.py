from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE
from app.database import init_db
from app.routes import (
    auth,
    backup,
    care,
    journal,
    library,
    notifications,
    plants,
    push,
    quick_links,
    rooms,
    settings,
    users,
    v1,
    weather,
)
from app.services import snapshots
from app.services.notifications import notification_worker
from app.services.push import vapid_problem


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    problem = vapid_problem()
    if problem and problem != "not set":
        print(f"browser push disabled: {problem}")
    stop = threading.Event()
    workers = []
    if os.getenv("PLANTS_NOTIFY_WORKER", "true").lower() == "true":
        workers.append(notification_worker)
    if snapshots.enabled():
        workers.append(snapshots.backup_worker)
    threads = [threading.Thread(target=worker, args=(stop,), daemon=True) for worker in workers]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=2)


app = FastAPI(lifespan=lifespan, title="Plants", version="0.6.2", docs_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
    if request.url.path == "/api/docs":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net"
        )
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'; object-src 'none'; img-src 'self' data: blob:; "
            "script-src 'self'; style-src 'self' 'unsafe-inline'"
        )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(auth.router)
app.include_router(rooms.router)
app.include_router(plants.router)
app.include_router(care.router)
app.include_router(quick_links.router)
app.include_router(journal.router)
app.include_router(library.router)
app.include_router(weather.router)
app.include_router(settings.router)
app.include_router(users.router)
app.include_router(v1.router)
app.include_router(notifications.router)
app.include_router(push.router)
app.include_router(backup.router)

app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(BASE / "static" / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
@app.get("/login", include_in_schema=False)
def index():
    return FileResponse(BASE / "static" / "index.html", headers={"Cache-Control": "no-cache"})
