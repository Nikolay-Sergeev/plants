from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app import config
from app.library import LIBRARY
from app.schedule import today


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def db(*, write: bool = False):
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        if write:
            # Keep the active-plant check and the care write in the same transaction.
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    finally:
        conn.close()


def set_setting(c, key: str, value: str) -> None:
    c.execute(
        "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_setting(c, key: str, default: str = "") -> str:
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def init_db() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    fresh = not config.DB_PATH.exists()
    with db() as c:
        c.executescript(
            """
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY,
          username TEXT NOT NULL UNIQUE COLLATE NOCASE,
          password_hash TEXT NOT NULL,
          salt TEXT NOT NULL,
          is_admin INTEGER NOT NULL DEFAULT 0,
          active INTEGER NOT NULL DEFAULT 1,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          expires_at TEXT NOT NULL,
          created_at TEXT NOT NULL,
          via_token INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS api_tokens (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          token_hash TEXT NOT NULL UNIQUE,
          prefix TEXT NOT NULL,
          created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          created_at TEXT NOT NULL,
          last_used_at TEXT,
          revoked INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS rooms (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL UNIQUE COLLATE NOCASE,
          sort INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS plants (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          species TEXT NOT NULL DEFAULT '',
          room_id INTEGER REFERENCES rooms(id) ON DELETE SET NULL,
          acquired TEXT,
          pot_size TEXT NOT NULL DEFAULT '',
          pot_material TEXT NOT NULL DEFAULT '',
          light TEXT NOT NULL DEFAULT '',
          notes TEXT NOT NULL DEFAULT '',
          info TEXT NOT NULL DEFAULT '',
          care_source TEXT NOT NULL DEFAULT '',
          outdoor INTEGER NOT NULL DEFAULT 0,
          archived_on TEXT,
          photo TEXT,
          created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY,
          plant_id INTEGER NOT NULL REFERENCES plants(id) ON DELETE CASCADE,
          kind TEXT NOT NULL,
          label TEXT NOT NULL DEFAULT '',
          interval_days INTEGER NOT NULL,
          winter_interval_days INTEGER,
          last_done TEXT,
          cycle_start TEXT,
          snoozed_until TEXT,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          plant_id INTEGER NOT NULL REFERENCES plants(id) ON DELETE CASCADE,
          task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
          kind TEXT NOT NULL DEFAULT '',
          action TEXT NOT NULL,
          date TEXT NOT NULL,
          note TEXT NOT NULL DEFAULT '',
          photo TEXT,
          user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
          via TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS push_subscriptions (
          id INTEGER PRIMARY KEY,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          endpoint TEXT NOT NULL UNIQUE,
          p256dh TEXT NOT NULL,
          auth TEXT NOT NULL,
          user_agent TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          last_success_at TEXT,
          last_error TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS quick_links (
          task_id INTEGER PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
          token TEXT NOT NULL UNIQUE,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_tasks_plant ON tasks(plant_id);
        CREATE INDEX IF NOT EXISTS idx_events_plant ON events(plant_id, date);
        CREATE INDEX IF NOT EXISTS idx_events_journal ON events(date, id);
        """
        )
        plant_columns = {row[1] for row in c.execute("PRAGMA table_info(plants)")}
        if "info" not in plant_columns:
            c.execute("ALTER TABLE plants ADD COLUMN info TEXT NOT NULL DEFAULT ''")
        if "archived_on" not in plant_columns:
            c.execute("ALTER TABLE plants ADD COLUMN archived_on TEXT")
        # Sessions created before token sign-in was scoped can't be told apart, so
        # everyone signs in again once rather than letting an old token session keep full access.
        if "via_token" not in {row[1] for row in c.execute("PRAGMA table_info(sessions)")}:
            c.execute("ALTER TABLE sessions ADD COLUMN via_token INTEGER NOT NULL DEFAULT 0")
            c.execute("DELETE FROM sessions")
        if fresh:
            seed_example(c)


def seed_example(c) -> None:
    stamp = now_iso()
    room = c.execute("INSERT INTO rooms(name,sort) VALUES('Living room',0)").lastrowid
    lib = LIBRARY[0]
    pid = c.execute(
        """INSERT INTO plants(name,species,room_id,light,notes,care_source,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?)""",
        (
            "Example pothos",
            lib["species"],
            room,
            lib["light"],
            lib["care"] + " This is an example plant; edit or delete it.",
            lib["source"],
            stamp,
            stamp,
        ),
    ).lastrowid
    c.execute(
        "INSERT INTO tasks(plant_id,kind,interval_days,created_at) VALUES(?,?,?,?)",
        (pid, "water", lib["water_days"], today().isoformat()),
    )


FEATURES = ("growth_timeline", "quick_links", "care_suggestions", "token_login", "plant_info")


def feature_on(c, name: str) -> bool:
    return get_setting(c, f"feature_{name}", "1") == "1"
