"""Private daily JSON backups. Never touch user exports or deployment backups."""

import json
import os
import re
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from app import config
from app.database import db
from app.services.backup import export_backup, verify_backup

DAILY = re.compile(r"plants-\d{4}-\d{2}-\d{2}\.json")


def enabled():
    return os.getenv("PLANTS_BACKUP_WORKER", "true").lower() == "true"


def directory():
    return config.DB_PATH.parent / "daily-backups"


def snapshots():
    return sorted(p for p in directory().glob("plants-*.json") if DAILY.fullmatch(p.name) and not p.is_symlink())


def save_daily(day: date):
    target = directory() / f"plants-{day.isoformat()}.json"
    if target.exists():
        return
    with db() as c:
        if not c.execute("SELECT 1 FROM users WHERE active AND is_admin").fetchone():
            return
    directory().mkdir(mode=0o700, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=directory(), delete=False) as out:
        staged = Path(out.name)
        try:
            json.dump(export_backup(), out)
            out.flush()
            os.fsync(out.fileno())
            with staged.open() as source:
                verify_backup(json.load(source))
            # Publish without overwriting an existing copy, even with multiple workers.
            os.link(staged, target)
        finally:
            staged.unlink(missing_ok=True)
    for old in snapshots()[:-7]:
        old.unlink(missing_ok=True)


def backup_worker(stop: Event):
    while not stop.is_set():
        try:
            save_daily(date.today())
        except Exception as exc:
            print(f"Daily backup failed ({type(exc).__name__}). Check storage and photo audit.", flush=True)
        stop.wait(3600)
