from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException, Request

from app.auth import current_user
from app.database import db
from app.schemas import RoomIn
from app.services.rooms import resolve_room, rooms_list

router = APIRouter()


@router.get("/api/rooms")
def list_rooms(request: Request):
    current_user(request)
    with db() as c:
        return rooms_list(c)


@router.post("/api/rooms", status_code=201)
def add_room(body: RoomIn, request: Request):
    current_user(request)
    with db() as c:
        rid = resolve_room(c, None, body.name)
        return next(r for r in rooms_list(c) if r["id"] == rid)


@router.put("/api/rooms/{room_id}")
def rename_room(room_id: int, body: RoomIn, request: Request):
    current_user(request)
    with db() as c:
        if not c.execute("SELECT 1 FROM rooms WHERE id=?", (room_id,)).fetchone():
            raise HTTPException(404, "Room not found")
        try:
            c.execute("UPDATE rooms SET name=? WHERE id=?", (body.name.strip(), room_id))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "A room with that name already exists")
        return next(r for r in rooms_list(c) if r["id"] == room_id)


@router.delete("/api/rooms/{room_id}")
def delete_room(room_id: int, request: Request):
    current_user(request)
    with db() as c:
        if not c.execute("DELETE FROM rooms WHERE id=?", (room_id,)).rowcount:
            raise HTTPException(404, "Room not found")
    return {"ok": True}
