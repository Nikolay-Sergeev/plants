from __future__ import annotations

import html
import re

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from app.auth import client_ip, current_user, quick_retry_after, record_quick_failure
from app.config import (
    TASK_DONE_WORDS,
    TASK_LABELS,
)
from app.database import db, feature_on, get_setting
from app.schedule import today
from app.services.care import apply_care

router = APIRouter()


def quick_page(title: str, body: str, status: int = 200, auto: bool = False) -> HTMLResponse:
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{html.escape(title)}</title>
<link rel="icon" href="/static/icon.svg">
<style>
body{{font:17px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#0d1117;color:#f1f5f9;
display:flex;min-height:100vh;align-items:center;justify-content:center;padding:20px;box-sizing:border-box}}
main{{background:#151b23;border:1px solid #2b3545;border-radius:16px;box-shadow:0 16px 40px rgba(0,0,0,.35);padding:28px 24px;max-width:380px;width:100%;text-align:center}}
h1{{font-size:22px;margin:8px 0 6px}} p{{margin:8px 0;color:#93a4b8}} .big{{font-size:44px}}
button{{font:inherit;font-weight:600;background:#567e55;color:#fff;border:0;border-radius:12px;padding:14px 20px;width:100%;margin-top:14px;cursor:pointer}}
button:disabled{{opacity:.6}} a{{color:#58a6ff}}
</style></head>
<body><main{' data-auto="1"' if auto else ''}>{body}</main>
<script src="/static/quick.js"></script></body></html>"""
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


def quick_denied(request: Request) -> HTMLResponse | None:
    """Rate limit quick links: wrong tokens (guessing) and plain volume, both per client IP."""
    retry = quick_retry_after(client_ip(request))
    if retry:
        resp = quick_page("Too many tries", '<div class="big">⏳</div><h1>Too many tries</h1><p>Try again in a few minutes.</p>', 429)
        resp.headers["Retry-After"] = str(retry)
        return resp
    return None


def quick_find(c, token: str, request: Request):
    """The task and plant behind a quick-link token, or None (and a strike against the caller's IP)."""
    row = None
    if re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token or ""):
        row = c.execute(
            """SELECT t.*, p.name AS plant_name, p.archived_on FROM quick_links q JOIN tasks t ON t.id=q.task_id
            JOIN plants p ON p.id=t.plant_id WHERE q.token=?""",
            (token,),
        ).fetchone()
    if not row:
        record_quick_failure(client_ip(request))
    return row


def quick_action(a: str, days: int | None) -> tuple[str, int | None]:
    if a == "snooze":
        return "snooze", days if days and 1 <= days <= 30 else 1
    return "done", None


def quick_words(task, action: str, days: int | None) -> str:
    if action == "snooze":
        return f"snoozed {days} day{'s' if days != 1 else ''}"
    return TASK_DONE_WORDS.get(task["kind"], "done") if not task["label"] else f"{task['label'].lower()} done"
QUICK_OFF = '<div class="big">🔒</div><h1>Link not active</h1><p>Quick links are turned off, or this link was reset. Open Plants to log care.</p>'
QUICK_BAD = '<div class="big">🤔</div><h1>Link not found</h1><p>This quick link doesn\'t exist anymore. The task may have been deleted or the links reset.</p>'
QUICK_ARCHIVED = '<div class="big">🪦</div><h1>Care paused</h1><p>This plant is in the graveyard. Restore it in Plants to resume care.</p>'


@router.get("/q/{token}", include_in_schema=False)
def quick_open(token: str, request: Request, a: str = "done", days: int | None = None):
    denied = quick_denied(request)
    if denied:
        return denied
    with db() as c:
        if not feature_on(c, "quick_links"):
            return quick_page("Link not active", QUICK_OFF, 404)
        task = quick_find(c, token, request)
        if not task:
            return quick_page("Link not found", QUICK_BAD, 404)
        if task["archived_on"]:
            return quick_page("Care paused", QUICK_ARCHIVED, 409)
        action, days = quick_action(a, days)
        name = html.escape(task["plant_name"])
        label = TASK_LABELS.get(task["kind"], "Care") if not task["label"] else task["label"]
        verb = f"Snooze {html.escape(label.lower())} {days} day{'s' if days != 1 else ''}" if action == "snooze" \
            else f"Mark {html.escape(quick_words(task, 'done', None))}"
    body = f"""<div class="big">🪴</div><h1>{name}</h1><p id="quick-status">Tap to confirm.</p>
<form method="post"><input type="hidden" name="a" value="{action}"><input type="hidden" name="days" value="{days or ''}">
<button type="submit">{verb}</button></form>"""
    return quick_page(f"{task['plant_name']} · {label}", body, auto=True)


@router.post("/q/{token}", include_in_schema=False)
def quick_submit(token: str, request: Request, a: str = Form(default="done"), days: str = Form(default="")):
    denied = quick_denied(request)
    if denied:
        return denied
    with db(write=True) as c:
        if not feature_on(c, "quick_links"):
            return quick_page("Link not active", QUICK_OFF, 404)
        task = quick_find(c, token, request)
        if not task:
            return quick_page("Link not found", QUICK_BAD, 404)
        if task["archived_on"]:
            return quick_page("Care paused", QUICK_ARCHIVED, 409)
        action, n = quick_action(a, int(days) if days.isdigit() else None)
        name = html.escape(task["plant_name"])
        base = get_setting(c, "public_url", "").strip().rstrip("/") or ""
        open_link = f'<p><a href="{html.escape(base)}/#/plant/{task["plant_id"]}">Open {name} in Plants</a></p>'
        already = action == "done" and c.execute(
            "SELECT 1 FROM events WHERE task_id=? AND action='done' AND date=?", (task["id"], today().isoformat())
        ).fetchone()
        if already:
            return quick_page("Already logged", f'<div class="big">✅</div><h1>{name}</h1><p>Already {html.escape(quick_words(task, "done", None))} today. Nothing changed.</p>{open_link}')
        apply_care(c, task, action, None, days=n, via="Quick link")
    words = html.escape(quick_words(task, action, n))
    return quick_page("Logged", f'<div class="big">{"💤" if action == "snooze" else "✅"}</div><h1>{name}</h1><p>Logged: {words}{" today" if action == "done" else ""}.</p>{open_link}')


@router.post("/api/quick-links/reset")
def reset_quick_links(request: Request):
    current_user(request, True)
    with db() as c:
        n = c.execute("DELETE FROM quick_links").rowcount
    return {"ok": True, "reset": n}
