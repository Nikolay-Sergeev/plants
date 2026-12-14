from __future__ import annotations

import json
import time
from datetime import datetime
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
    try:
        repeat = int(get_setting(c, "overdue_repeat_days", NOTIFY_DEFAULTS["overdue_repeat_days"]))
    except ValueError:
        repeat = 2
    on = now.date()
    out = []
    for item in due_items(c, 0, for_notifications=True):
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


def mark_announced(c, key: str, items: list[dict[str, Any]], now: datetime) -> None:
    state = json.loads(get_setting(c, key, "{}") or "{}")
    for item in items:
        state[str(item["task_id"])] = {
            "created": item["task_created_at"], "due": item["next_due"], "sent": now.date().isoformat(),
        }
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
        want_push = push_configured() and c.execute(
            "SELECT 1 FROM push_subscriptions s JOIN users u ON u.id=s.user_id WHERE u.active=1 LIMIT 1"
        ).fetchone() is not None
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
            items = notification_items(c, now, "push_state")
            if items:
                send_push_alerts(c, cfg["notify_mode"], items, app_name)
                mark_announced(c, "push_state", items, now)
                counts.append(len(items))
    if errors:
        raise RuntimeError("; ".join(errors))
    return max(counts)


def notification_worker() -> None:
    while True:
        try:
            run_notification_check()
        except Exception as exc:
            print(f"notification check failed: {exc}")
        time.sleep(600)
