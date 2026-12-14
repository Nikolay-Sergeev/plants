"""Export records and publish a restore only after all referenced photos are ready."""

import base64
import secrets
import sqlite3
from contextlib import ExitStack

from fastapi import HTTPException

from app import config
from app.config import PHOTO_MAX_BYTES, STORED_NAME_RE
from app.database import db, now_iso
from app.services.photos import sniff_image

BACKUP_TABLES = ("settings", "users", "api_tokens", "rooms", "plants", "tasks", "events")
BACKUP_DELETE_ORDER = ("push_subscriptions", "events", "tasks", "plants", "rooms", "api_tokens", "sessions", "users", "settings")


def export_backup():
    with db() as c:
        tables = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t}")] for t in BACKUP_TABLES}
    tables["settings"] = [r for r in tables["settings"] if r["key"] not in ("notify_state", "push_state")]
    names = {r["photo"] for r in tables["plants"] if r["photo"]} | {r["photo"] for r in tables["events"] if r["photo"]}
    files = {}
    for name in names:
        if STORED_NAME_RE.fullmatch(name or "") and (config.PHOTOS_DIR / name).is_file():
            files[name] = base64.b64encode((config.PHOTOS_DIR / name).read_bytes()).decode("ascii")
    return {"app": "plants", "version": 1, "exported_at": now_iso(), "tables": tables, "photos": files}


def validate_backup(data):
    if not isinstance(data, dict) or data.get("app") != "plants" or not isinstance(data.get("tables"), dict):
        raise HTTPException(400, "That file isn't a Plants backup")
    tables = data["tables"]
    for table in BACKUP_TABLES:
        rows = tables.get(table, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise HTTPException(400, "Invalid backup table")
    if not {"users", "plants", "tasks", "events"}.issubset(tables):
        raise HTTPException(400, "Missing backup tables")
    if not any(u.get("is_admin") == 1 and u.get("active", 1) == 1 for u in tables["users"]):
        raise HTTPException(400, "Backup has no active administrator; refusing to lock you out")
    photos = data.get("photos", {})
    if not isinstance(photos, dict):
        raise HTTPException(400, "Invalid backup photos")
    return tables, photos


def restore_photo(name, encoded, cleanup):
    if not isinstance(name, str) or not STORED_NAME_RE.fullmatch(name) or not isinstance(encoded, str):
        raise HTTPException(400, "Missing or invalid backup photo")
    try:
        content = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise HTTPException(400, "Invalid backup photo encoding") from exc
    path = config.PHOTOS_DIR / name
    if len(content) > PHOTO_MAX_BYTES or sniff_image(content) != path.suffix:
        raise HTTPException(400, "Invalid backup photo")
    if path.exists():
        if path.read_bytes() == content:
            return name
        # A restore must never overwrite a file referenced by the live database.
        path = config.PHOTOS_DIR / (secrets.token_hex(16) + path.suffix)
    with path.open("xb") as output:
        cleanup.callback(path.unlink, missing_ok=True)
        output.write(content)
    return path.name


def replace_tables(c, tables):
    cols = {t: {r[1] for r in c.execute(f"PRAGMA table_info({t})")} for t in BACKUP_TABLES}
    for t in BACKUP_DELETE_ORDER:
        c.execute(f"DELETE FROM {t}")
    for t in BACKUP_TABLES:
        for row in tables.get(t, []):
            keys = [k for k in row if k in cols[t]]
            if keys:
                c.execute(
                    f"INSERT INTO {t}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                    [row[k] for k in keys],
                )


def prepare_photos(tables, photos, cleanup):
    restored = {}
    for table in ("plants", "events"):
        for row in tables[table]:
            name = row.get("photo")
            if not name:
                continue
            if not isinstance(name, str):
                raise HTTPException(400, "Invalid backup photo name")
            if name not in restored:
                restored[name] = restore_photo(name, photos.get(name), cleanup)
            row["photo"] = restored[name]


def restore_backup(data):
    tables, photos = validate_backup(data)
    try:
        with ExitStack() as cleanup:
            with db(write=True) as c:
                prepare_photos(tables, photos, cleanup)
                replace_tables(c, tables)
            cleanup.pop_all()  # SQLite committed and now owns the new references.
    except (sqlite3.IntegrityError, sqlite3.ProgrammingError, OverflowError) as exc:
        raise HTTPException(400, "Invalid backup records") from exc
