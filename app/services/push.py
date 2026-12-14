from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any

from app.database import get_setting, now_iso

PUSH_TTL_SECONDS = 24 * 60 * 60
PUSH_MAX_PER_USER = 20


# Push services used by current browsers. The server only ever POSTs to these, so a signed-in user
# can't point it at an arbitrary host. Add more with PLANTS_PUSH_HOSTS (comma-separated suffixes).
PUSH_HOST_SUFFIXES = (
    "fcm.googleapis.com",  # Chrome, Edge on Android, Brave, Opera, Samsung Internet
    "google.com",  # Chromium builds without Google API keys (jmt17.google.com)
    "push.services.mozilla.com",  # Firefox
    "push.apple.com",  # Safari on macOS and iOS/iPadOS home-screen apps
    "notify.windows.com",  # Edge on Windows
)
B64URL_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")


def vapid_keys() -> tuple[str, str]:
    return (os.getenv("PLANTS_VAPID_PUBLIC_KEY", "").strip(), os.getenv("PLANTS_VAPID_PRIVATE_KEY", "").strip())
_vapid_checked: dict[tuple[str, str], str] = {}


def vapid_problem() -> str:
    """Empty when the VAPID key pair is set and valid; otherwise a short reason."""
    public, private = vapid_keys()
    if not public or not private:
        return "not set"
    if (public, private) not in _vapid_checked:
        _vapid_checked[(public, private)] = check_vapid_pair(public, private)
    return _vapid_checked[(public, private)]


def check_vapid_pair(public: str, private: str) -> str:
    try:
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid

        key = Vapid.from_string(private)
        raw = key.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        derived = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    except Exception:
        return "PLANTS_VAPID_PRIVATE_KEY is not a valid key"
    if derived != public.rstrip("="):
        return "PLANTS_VAPID_PUBLIC_KEY doesn't match the private key"
    return ""


def push_configured() -> bool:
    return vapid_problem() == ""


def vapid_subject(c=None) -> str:
    subject = os.getenv("PLANTS_VAPID_SUBJECT", "").strip()
    if subject:
        return subject
    base = get_setting(c, "public_url", "").strip() if c is not None else ""
    if base.startswith("https://"):
        return base
    return "mailto:admin@example.com"


def push_hosts() -> tuple[str, ...]:
    extra = tuple(h.strip().lower().lstrip(".") for h in os.getenv("PLANTS_PUSH_HOSTS", "").split(",") if h.strip())
    return PUSH_HOST_SUFFIXES + extra


def push_endpoint_allowed(endpoint: str) -> bool:
    try:
        url = urllib.parse.urlsplit(endpoint)
    except ValueError:
        return False
    host = (url.hostname or "").lower()
    if url.scheme != "https" or not host or url.username or url.password:
        return False
    return any(host == h or host.endswith("." + h) for h in push_hosts())


def webpush_send(sub: dict[str, Any], payload: str, subject: str) -> None:
    """Deliver one push message. Raises PushGone when the subscription no longer exists."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info=sub,
            data=payload,
            vapid_private_key=vapid_keys()[1],
            vapid_claims={"sub": subject},  # fresh dict: pywebpush writes the per-endpoint "aud" into it
            ttl=PUSH_TTL_SECONDS,
            timeout=10,
        )
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            raise PushGone(str(status)) from exc
        raise RuntimeError(f"push service returned {status or 'an error'}") from exc


class PushGone(Exception):
    """The browser unsubscribed or the subscription expired."""


def push_to_rows(c, rows, message: dict[str, Any]) -> dict[str, int]:
    """Send one message to each subscription row. Expired ones are deleted; errors are recorded."""
    payload = json.dumps(message)
    subject = vapid_subject(c)
    result = {"sent": 0, "removed": 0, "failed": 0}
    for row in rows:
        sub = {"endpoint": row["endpoint"], "keys": {"p256dh": row["p256dh"], "auth": row["auth"]}}
        try:
            webpush_send(sub, payload, subject)
        except PushGone:
            c.execute("DELETE FROM push_subscriptions WHERE id=?", (row["id"],))
            result["removed"] += 1
        except Exception as exc:
            c.execute("UPDATE push_subscriptions SET last_error=? WHERE id=?", (str(exc)[:200], row["id"]))
            print(f"push delivery failed: {exc}")
            result["failed"] += 1
        else:
            c.execute("UPDATE push_subscriptions SET last_success_at=?, last_error='' WHERE id=?", (now_iso(), row["id"]))
            result["sent"] += 1
    return result


def push_line(item: dict[str, Any]) -> str:
    when = f"overdue {-item['days']} day{'s' if item['days'] != -1 else ''}" if item["days"] < 0 else "due today"
    where = f" ({item['room']})" if item["room"] else ""
    return f"{item['label']} check: {item['plant_name']}{where} - {when}"


def push_messages(mode: str, items: list[dict[str, Any]], app_name: str) -> list[dict[str, Any]]:
    if mode == "each":
        return [
            {"title": f"{app_name}: {i['plant_name']}", "body": push_line(i) + "\nCheck the soil before watering.",
             "tag": f"plants-task-{i['task_id']}", "url": "/#/"}
            for i in items
        ]
    n = len(items)
    lines = [push_line(i) for i in items[:6]]
    if n > 6:
        lines.append(f"and {n - 6} more")
    return [{"title": f"{app_name}: {n} plant{'s' if n != 1 else ''} to check", "body": "\n".join(lines),
             "tag": "plants-due", "url": "/#/"}]


def send_push_alerts(c, row, mode, items, app_name):
    """Return only tasks accepted for this device, including partial success in each mode."""
    sent = []
    if not items:
        return sent
    for index, message in enumerate(push_messages(mode, items, app_name)):
        result = push_to_rows(c, [row], message)
        if result["removed"]:
            break
        if result["sent"]:
            sent.extend([items[index]] if mode == "each" else items)
    return sent
