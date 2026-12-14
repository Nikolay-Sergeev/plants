from datetime import date, timedelta

from fastapi.testclient import TestClient

from app import database, main
from app.services import care, notifications

from .helpers import days_ago, setup_admin


def test_notifications_digest_repeat_and_quiet_hours(tmp_path, monkeypatch):
    from datetime import datetime
    sent = []
    monkeypatch.setattr(notifications, "send_notification", lambda urls, title, body: (sent.append((title, body)) or (True, "")))
    with TestClient(main.app) as c:
        setup_admin(c)
        c.post("/api/plants", json={"name": "Fern", "room": "Bath",
                                     "tasks": [{"kind": "water", "interval_days": 3, "last_done": days_ago(5)}]})
        c.put("/api/notifications", json={"notify_urls": "json://localhost", "notify_hour": 8,
                                           "quiet_start": 21, "quiet_end": 7, "overdue_repeat_days": 2,
                                           "public_url": "https://plants.example.com"})
    today = date.today()
    at = lambda h, d=0: datetime(today.year, today.month, today.day, h) + timedelta(days=d)  # noqa: E731
    assert notifications.run_notification_check(at(22)) == 0  # quiet hours
    assert notifications.run_notification_check(at(7)) == 0  # before send hour
    assert notifications.run_notification_check(at(9)) == 2  # example pothos + fern
    assert "check soil" in sent[0][1].lower() or "Check the soil" in sent[0][1]
    assert "Watered? Tap: https://plants.example.com/q/" in sent[0][1]  # one-tap link, no API token in it
    assert notifications.run_notification_check(at(10)) == 0  # already sent
    assert notifications.run_notification_check(at(9, 2)) >= 1  # overdue repeat


def test_reused_task_id_gets_new_reminders(tmp_path):
    from datetime import datetime
    now = datetime.now()
    channels = ("notify_state", "push_state")
    with TestClient(main.app) as c:
        setup_admin(c)
        old = c.post("/api/plants", json={"name": "Old"}).json()
        with database.db() as db:
            for channel in channels:
                notifications.mark_announced(db, channel, notifications.notification_items(db, now, channel), now)
        assert c.delete(f"/api/plants/{old['id']}").is_success
        new = c.post("/api/plants", json={"name": "New"}).json()
        assert new["tasks"][0]["id"] == old["tasks"][0]["id"]
        with database.db() as db:
            for channel in channels:
                items = notifications.notification_items(db, now, channel)
                assert [item["plant_name"] for item in items] == ["New"]
                notifications.mark_announced(db, channel, items, now)
                assert not notifications.notification_items(db, now, channel)


def test_upgrade_keeps_legacy_reminders_until_task_replaced(tmp_path):
    import json
    from datetime import datetime
    now = datetime.now()
    with TestClient(main.app) as c:
        setup_admin(c)
        with database.db() as db:
            item, = care.due_items(db, 0)
            task_id = item["task_id"]
            legacy = {"due": item["next_due"], "sent": now.date().isoformat()}
            database.set_setting(db, "notify_state", json.dumps({str(task_id): legacy}))
            assert not notifications.notification_items(db, now)
        assert c.delete(f"/api/tasks/{task_id}").is_success
        assert c.post(f"/api/plants/{item['plant_id']}/tasks", json={"interval_days": 7}).is_success
        with database.db() as db:
            replacement, = notifications.notification_items(db, now)
            assert replacement["task_id"] == task_id
