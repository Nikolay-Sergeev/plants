from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def resolve_room(c, room_id: int | None, room_name: str | None) -> int | None:
    if room_name is not None and room_name.strip():
        name = room_name.strip()
        row = c.execute("SELECT id FROM rooms WHERE name=? COLLATE NOCASE", (name,)).fetchone()
        if row:
            return row["id"]
        sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM rooms").fetchone()[0]
        return c.execute("INSERT INTO rooms(name,sort) VALUES(?,?)", (name, sort)).lastrowid
    if room_id is not None:
        if not c.execute("SELECT 1 FROM rooms WHERE id=?", (room_id,)).fetchone():
            raise HTTPException(400, "Room not found")
    return room_id


def rooms_list(c) -> list[dict[str, Any]]:
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "plants": c.execute(
                "SELECT COUNT(*) FROM plants WHERE room_id=? AND archived_on IS NULL", (r["id"],)
            ).fetchone()[0],
        }
        for r in c.execute("SELECT * FROM rooms ORDER BY sort, name COLLATE NOCASE")
    ]
