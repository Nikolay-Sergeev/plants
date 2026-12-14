from __future__ import annotations

import secrets
from typing import Any

from app.database import feature_on, get_setting, now_iso


def quick_token(c, task_id: int) -> str:
    row = c.execute("SELECT token FROM quick_links WHERE task_id=?", (task_id,)).fetchone()
    if row:
        return row["token"]
    token = secrets.token_urlsafe(18)
    c.execute("INSERT INTO quick_links(task_id,token,created_at) VALUES(?,?,?)", (task_id, token, now_iso()))
    return token


def quick_links_for(c, task_id: int) -> dict[str, str]:
    base = get_setting(c, "public_url", "").strip().rstrip("/")
    url = f"{base}/q/{quick_token(c, task_id)}"
    return {"done": url, "snooze_1": f"{url}?a=snooze&days=1", "snooze_3": f"{url}?a=snooze&days=3"}


def with_quick_links(c, tasks: list[dict[str, Any]], key: str = "id") -> None:
    if not feature_on(c, "quick_links"):
        return
    for t in tasks:
        t["quick_links"] = quick_links_for(c, t[key])
