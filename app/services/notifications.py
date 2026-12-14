from __future__ import annotations

import hashlib
import json
from datetime import datetime
from threading import Event
from typing import Any

from app.database import db, get_setting, set_setting
from app.schedule import iso_date
from app.services.care import due_items
from app.services.push import push_configured, send_push_alerts

NOTIFY_DEFAULTS = {
    "notify_urls": "",
    "notify_mode": "digest",
    "notify_hour": "8",
    "quiet_start": "21",
    "quiet_end": "8",
    "overdue_repeat_days": "2",
    "public_url": "",
}


def send_notification(urls: str, title: str, body: str) -> tuple[bool, str]:
    targets = urls.split()
    if not targets:
        return False, "no notification URLs"
    try:
        import apprise
    except ImportError:
        return False, "apprise is not installed"
    ap = apprise.Apprise()
    for url in targets:
        ap.add(url)
    if ap.notify(title=title, body=body):
        return True, ""
    return False, "delivery failed; check the URL and its service"


def in_quiet_hours(hour: int, start: int, end: int) -> bool:
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


def notification_items(c, now: datetime, state_key: str = "notify_state") -> list[dict[str, Any]]:
    """Due/overdue tasks that should be announced now, honoring the repeat setting."""
    state = json.loads(get_setting(c, state_key, "{}") or "{}")
    return pending_items(due_items(c, 0, for_notifications=True), state, now, repeat_days(c))


def repeat_days(c):
    try:
        repeat = int(get_setting(c, "overdue_repeat_days", NOTIFY_DEFAULTS["overdue_repeat_days"]))
    except ValueError:
        repeat = 2
    return repeat


def pending_items(items, state, now, repeat):
    on = now.date()
    out = []
    for item in items:
        prev = state.get(str(item["task_id"]))
        created = item["task_created_at"]
        # Older tasks and their saved notification state used only a calendar date.
        same_task = prev and prev.get("created", created[:10]) == created
        if not same_task or prev.get("due") != item["next_due"]:
            out.append(item)
        elif item["state"] == "overdue" and repeat > 0:
            sent = iso_date(prev.get("sent"))
            if sent and (on - sent).days >= repeat:
                out.append(item)
    return out


def describe(item: dict[str, Any], base: str) -> str:
    if item["days"] < 0:
        when = f"overdue {-item['days']} day{'s' if item['days'] != -1 else ''}"
    else:
        when = "due today"
    where = f" ({item['room']})" if item["room"] else ""
    line = f"{item['label']} check: {item['plant_name']}{where} - {when}"
    links = item.get("quick_links")
    if base and links:
        line += f"\n{'Watered' if item['kind'] == 'water' else 'Done'}? Tap: {links['done']}"
    elif base:
        line += f"\n{base.rstrip('/')}/#/plant/{item['plant_id']}"
    return line


def record_delivery(state, items, now):
    for item in items:
        state[str(item["task_id"])] = {
            "created": item["task_created_at"], "due": item["next_due"], "sent": now.date().isoformat(),
        }


def mark_announced(c, key: str, items: list[dict[str, Any]], now: datetime) -> None:
    state = json.loads(get_setting(c, key, "{}") or "{}")
    record_delivery(state, items, now)
    live = {str(r[0]) for r in c.execute("SELECT id FROM tasks")}
    state = {k: v for k, v in state.items() if k in live}
    set_setting(c, key, json.dumps(state))


def send_apprise_alerts(cfg: dict[str, str], items, app_name: str, base: str) -> None:
    footer = "Check the soil before watering."
    if cfg["notify_mode"] == "each":
        for item in items:
            ok, detail = send_notification(
                cfg["notify_urls"], f"{app_name}: {item['plant_name']}", describe(item, base) + "\n" + footer
            )
            if not ok:
                raise RuntimeError(detail)
    else:
        body = "\n".join(describe(i, base) for i in items) + "\n\n" + footer
        n = len(items)
        ok, detail = send_notification(cfg["notify_urls"], f"{app_name}: {n} plant{'s' if n != 1 else ''} to check", body)
        if not ok:
            raise RuntimeError(detail)


def deliver_push(c, mode, app_name, now):
    rows = c.execute(
        "SELECT s.* FROM push_subscriptions s JOIN users u ON u.id=s.user_id WHERE u.active=1"
    ).fetchall()
    if not rows:
        return 0
    saved = json.loads(get_setting(c, "push_state", "{}") or "{}")
    previous = saved.get("devices", {})
    # Before per-device receipts, one record applied to every subscribed device.
    legacy = {} if "devices" in saved else saved
    receipts = {}
    delivered = set()
    due = due_items(c, 0, for_notifications=True)
    live = {str(r[0]) for r in c.execute("SELECT id FROM tasks")}
    repeat = repeat_days(c)
    for row in rows:
        device = hashlib.sha256(row["endpoint"].encode()).hexdigest()
        state = {k: v for k, v in previous.get(device, legacy).items() if k in live}
        items = pending_items(due, state, now, repeat)
        sent = send_push_alerts(c, row, mode, items, app_name)
        record_delivery(state, sent, now)
        delivered.update(item["task_id"] for item in sent)
        receipts[device] = state
    updated = {"devices": receipts}
    if saved != updated:
        set_setting(c, "push_state", json.dumps(updated))
    return len(delivered)


def run_notification_check(now: datetime | None = None, force: bool = False) -> int:
    """Send due-care alerts through Apprise and browser push.

    Both channels share the schedule (send-from hour, quiet hours, repeat) but keep their own
    "already announced" state, so a failing Apprise URL never blocks push or the other way round.
    Returns how many items were announced on the busiest channel.
    """
    now = now or datetime.now().astimezone()
    errors: list[str] = []
    counts = [0]
    with db() as c:
        cfg = {k: get_setting(c, k, v) for k, v in NOTIFY_DEFAULTS.items()}
        want_apprise = bool(cfg["notify_urls"].strip())
        want_push = push_configured()
        if not want_apprise and not want_push:
            return 0
        if not force:
            if in_quiet_hours(now.hour, int(cfg["quiet_start"]), int(cfg["quiet_end"])):
                return 0
            if now.hour < int(cfg["notify_hour"]):
                return 0
        app_name = get_setting(c, "app_name", "Your Plants")
        base = cfg["public_url"].strip()
        if want_apprise:
            items = notification_items(c, now, "notify_state")
            if items:
                try:
                    send_apprise_alerts(cfg, items, app_name, base)
                    mark_announced(c, "notify_state", items, now)
                    counts.append(len(items))
                except Exception as exc:  # keep going so push still goes out
                    errors.append(f"apprise: {exc}")
        if want_push:
            counts.append(deliver_push(c, cfg["notify_mode"], app_name, now))
    if errors:
        raise RuntimeError("; ".join(errors))
    return max(counts)


def notification_worker(stop: Event) -> None:
    while not stop.is_set():
        try:
            run_notification_check()
        except Exception as exc:
            print(f"notification check failed: {exc}")
        stop.wait(600)
