"""Export records and publish a restore only after all referenced photos are ready."""

import base64
import hashlib
import json
import secrets
import sqlite3
from contextlib import ExitStack, closing

from fastapi import HTTPException

from app import config
from app.config import PHOTO_MAX_BYTES, STORED_NAME_RE
from app.database import db, now_iso
from app.services.photos import sniff_image

BACKUP_TABLES = ("settings", "users", "api_tokens", "rooms", "plants", "tasks", "events")
BACKUP_DELETE_ORDER = ("push_subscriptions", "events", "tasks", "plants", "rooms", "api_tokens", "sessions", "users", "settings")


def referenced_photos(tables):
    return {row["photo"] for table in ("plants", "events") for row in tables[table] if row.get("photo")}


def read_photo(name):
    if not isinstance(name, str) or not STORED_NAME_RE.fullmatch(name):
        raise ValueError("Invalid photo name")
    path = config.PHOTOS_DIR / name
    if path.is_symlink() or path.stat().st_size > PHOTO_MAX_BYTES:
        raise ValueError("Invalid photo file")
    content = path.read_bytes()
    if sniff_image(content) != path.suffix:
        raise ValueError("Invalid photo format")
    return content


def photo_audit():
    with db() as c:
        names = {r[0] for r in c.execute("SELECT photo FROM plants UNION SELECT photo FROM events") if r[0]}
    stored = {p.name for p in config.PHOTOS_DIR.iterdir() if STORED_NAME_RE.fullmatch(p.name)}
    invalid = []
    for name in sorted(names & stored):
        try:
            read_photo(name)
        except (ValueError, OSError):
            invalid.append(name)
    return {"missing": sorted(names - stored), "invalid": invalid, "unreferenced": sorted(stored - names)}


def checksum(data):
    digest = hashlib.sha256()
    payload = {key: value for key, value in data.items() if key != "sha256"}
    for chunk in json.JSONEncoder(sort_keys=True, separators=(",", ":")).iterencode(payload):
        digest.update(chunk.encode())
    return digest.hexdigest()


def export_backup():
    with db() as c:
        c.execute("BEGIN")
        tables = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t}")] for t in BACKUP_TABLES}
    tables["settings"] = [r for r in tables["settings"] if r["key"] not in ("notify_state", "push_state")]
    try:
        files = {name: base64.b64encode(read_photo(name)).decode("ascii") for name in referenced_photos(tables)}
    except (ValueError, OSError) as exc:
        raise HTTPException(409, "Backup stopped. A photo is missing or unreadable. Run Check photos.") from exc
    data = {"app": "plants", "version": 1, "exported_at": now_iso(), "tables": tables, "photos": files}
    data["sha256"] = checksum(data)
    return data


def backup_tables(data):
    if not isinstance(data, dict) or data.get("app") != "plants" or not isinstance(data.get("tables"), dict):
        raise HTTPException(400, "That file isn't a Plants backup")
    tables = data["tables"]
    if data.get("version", 1) != 1:
        raise HTTPException(400, "Unsupported backup version")
    if "sha256" in data and data["sha256"] != checksum(data):
        raise HTTPException(400, "Backup checksum mismatch. Use a fresh copy of the original file.")
    return tables


def validate_backup(data):
    tables = backup_tables(data)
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


def decode_photo(name, encoded):
    if not isinstance(name, str) or not STORED_NAME_RE.fullmatch(name) or not isinstance(encoded, str):
        raise HTTPException(400, "Missing or invalid backup photo")
    try:
        content = base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise HTTPException(400, "Invalid backup photo encoding") from exc
    path = config.PHOTOS_DIR / name
    if len(content) > PHOTO_MAX_BYTES or sniff_image(content) != path.suffix:
        raise HTTPException(400, "Invalid backup photo")
    return content


def restore_photo(name, encoded, cleanup):
    content = decode_photo(name, encoded)
    path = config.PHOTOS_DIR / name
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


def verify_backup(data):
    """Rehearse a restore against an empty in-memory copy of the running schema."""
    tables, photos = validate_backup(data)
    for name in referenced_photos(tables):
        decode_photo(name, photos.get(name))
    with db() as source, closing(sqlite3.connect(":memory:")) as trial:
        trial.execute("PRAGMA foreign_keys=ON")
        for row in source.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            trial.execute(row[0])
        replace_tables(trial, tables)
        if trial.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Backup integrity check failed")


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
