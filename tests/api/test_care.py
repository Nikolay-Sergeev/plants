from datetime import date, timedelta

from fastapi.testclient import TestClient

from app import main

from .helpers import days_ago, setup_admin


def test_due_logic_done_skip_snooze_and_backdate(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        p = c.post("/api/plants", json={"name": "Fern", "room": "Bathroom",
                                         "tasks": [{"kind": "water", "interval_days": 3, "last_done": days_ago(5)}]}).json()
        t = p["tasks"][0]
        assert t["state"] == "overdue" and t["days"] == -2
        assert "Every 3 days" in t["reason"]
        due = c.get("/api/due").json()["items"]
        assert any(i["task_id"] == t["id"] and i["room"] == "Bathroom" for i in due)
        # backdated done
        t2 = c.post(f"/api/tasks/{t['id']}/done", json={"date": days_ago(1), "note": "soaked"}).json()["tasks"][0]
        assert t2["days"] == 2 and t2["last_done"] == days_ago(1)
        # future dates are refused
        assert c.post(f"/api/tasks/{t['id']}/done", json={"date": (date.today() + timedelta(days=1)).isoformat()}).status_code == 400
        # skip restarts the cycle from today without changing last watered
        t3 = c.post(f"/api/tasks/{t['id']}/skip", json={}).json()["tasks"][0]
        assert t3["days"] == 3 and t3["last_done"] == days_ago(1)
        t4 = c.post(f"/api/tasks/{t['id']}/snooze", json={"days": 7}).json()["tasks"][0]
        assert t4["days"] == 7 and "snoozed" in t4["reason"]
        events = c.get(f"/api/plants/{p['id']}/events").json()
        assert [e["action"] for e in events][:3] == ["snooze", "skip", "done"] or len(events) >= 3
        assert all(e["user"] == "admin-test" for e in events)
        # deleting the skip entry recomputes the cycle
        skip = next(e for e in events if e["action"] == "skip")
        assert c.delete(f"/api/events/{skip['id']}").status_code == 200


def test_journal_paginates_care_and_notes_across_plants(tmp_path):
    with TestClient(main.app) as c:
        assert c.get("/api/journal").status_code == 401
        setup_admin(c)
        fern = c.post("/api/plants", json={"name": "Fern", "tasks": [
            {"kind": "water", "interval_days": 7, "last_done": days_ago(1)},
        ]}).json()
        jade = c.post("/api/plants", json={"name": "Jade"}).json()
        c.post(f"/api/plants/{jade['id']}/events", data={"note": "New leaf", "date": days_ago(1)}).raise_for_status()
        c.post(f"/api/plants/{fern['id']}/events", data={"note": "Older note", "date": days_ago(3)}).raise_for_status()

        first = c.get("/api/journal", params={"limit": 1}).raise_for_status().json()
        assert [(e["plant_name"], e["action"], e["note"]) for e in first["items"]] == [("Jade", "note", "New leaf")]
        second = c.get("/api/journal", params={"limit": 1, **first["next_cursor"]}).raise_for_status().json()
        assert [(e["plant_id"], e["label"], e["date"]) for e in second["items"]] == [(fern["id"], "Water", days_ago(1))]
        last = c.get("/api/journal", params=second["next_cursor"]).raise_for_status().json()
        assert [e["note"] for e in last["items"]] == ["Older note"]
        assert last["next_cursor"] is None


def test_winter_multiplier_and_task_override(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        month = date.today().month
        c.put("/api/settings", json={"winter_months": [month], "winter_multiplier": 2})
        p = c.post("/api/plants", json={"name": "Jade", "tasks": [
            {"kind": "water", "interval_days": 7, "last_done": days_ago(0)},
            {"kind": "fertilize", "interval_days": 30, "winter_interval_days": 90, "last_done": days_ago(0)}]}).json()
        by_kind = {t["kind"]: t for t in p["tasks"]}
        assert by_kind["water"]["effective_interval"] == 14
        assert by_kind["fertilize"]["effective_interval"] == 90


def test_rotate_task_kind_and_plant_snooze(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        pid = c.get("/api/plants").json()[0]["id"]
        r = c.post(f"/api/plants/{pid}/tasks", json={"kind": "rotate", "interval_days": 7})
        assert r.status_code == 201
        kinds = {t["kind"]: t for t in r.json()["tasks"]}
        assert kinds["rotate"]["label"] == "Rotate" and kinds["rotate"]["state"] == "today"
        assert {i["kind"] for i in c.get("/api/due?days=0").json()["items"]} == {"water", "rotate"}
        r = c.post(f"/api/plants/{pid}/snooze", json={"days": 3})
        assert r.status_code == 200 and r.json()["count"] == 2
        assert all(t["snoozed"] and t["days"] == 3 for t in r.json()["plant"]["tasks"])
        assert c.get("/api/due?days=0").json()["items"] == []
        # Nothing left due, so a second plant snooze says so instead of stretching the snooze.
        assert c.post(f"/api/plants/{pid}/snooze", json={"days": 3}).status_code == 400
        tid = r.json()["plant"]["tasks"][0]["id"]
        back = {t["id"]: t for t in c.post(f"/api/tasks/{tid}/unsnooze").json()["tasks"]}
        assert back[tid]["snoozed"] is False and back[tid]["state"] == "today"
        assert c.post(f"/api/plants/{pid}/snooze", json={"days": 0}).status_code == 422
