from __future__ import annotations

import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("PLANTS_DATA_DIR", "/app/data"))
DB_PATH = DATA_DIR / "plants.db"
PHOTOS_DIR = DATA_DIR / "photos"
PHOTO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/heic": ".heic",
}
PHOTO_MAX_BYTES = 10 * 1024 * 1024
STORED_NAME_RE = re.compile(r"^[0-9a-f]{32}\.(?:jpg|png|webp|gif|heic)$")
UPLOAD_CHUNK = 1024 * 1024
COOKIE = "plants_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 260_000
LOGIN_LIMIT = 5
LOGIN_WINDOW_SECONDS = 15 * 60
API_LIMIT = 100
API_WINDOW_SECONDS = 60
API_FAIL_LIMIT = 5
API_FAIL_WINDOW_SECONDS = 15 * 60
WEATHER_TTL_SECONDS = 30 * 60
TASK_KINDS = ("water", "fertilize", "mist", "repot", "rotate", "custom")
TASK_LABELS = {
    "water": "Water",
    "fertilize": "Fertilize",
    "mist": "Mist",
    "repot": "Repot",
    "rotate": "Rotate",
    "custom": "Care",
}


# Past-tense wording for one-tap links and their confirmation page.
TASK_DONE_WORDS = {
    "water": "watered",
    "fertilize": "fertilized",
    "mist": "misted",
    "repot": "repotted",
    "rotate": "rotated",
    "custom": "done",
}
QUICK_FAIL_LIMIT = 20
QUICK_FAIL_WINDOW_SECONDS = 15 * 60
