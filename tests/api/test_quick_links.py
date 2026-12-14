from datetime import date

from fastapi.testclient import TestClient

from app import auth, main

from .helpers import setup_admin


def test_quick_links_log_without_auth_and_stay_scoped(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        c.put("/api/notifications", json={"public_url": "https://plants.example.com"})
        pid = c.get("/api/plants").json()[0]["id"]
        c.post(f"/api/plants/{pid}/tasks", json={"kind": "mist", "interval_days": 3})
        item = next(i for i in c.get("/api/due").json()["items"] if i["kind"] == "water")
        links = item["quick_links"]
        assert links["done"].startswith("https://plants.example.com/q/")
        api_token = c.post("/api/tokens", json={"name": "Digest"}).json()["token"]
        assert api_token not in str(links)
        path = links["done"].removeprefix("https://plants.example.com")
    anon = TestClient(main.app)
    # Opening the link (what a chat app's link preview does) changes nothing.
    r = anon.get(path)
    assert r.status_code == 200 and "Mark watered" in r.text and "noindex" in r.headers["x-robots-tag"]
    assert "script-src 'self'" in r.headers["content-security-policy"]
    with TestClient(main.app) as c:
        c.post("/api/login", json={"username": "admin-test", "password": "password-123"})
        assert c.get(f"/api/plants/{pid}/events").json() == []
    r = anon.post(path, data={"a": "done"})
    assert r.status_code == 200 and "Logged: watered today" in r.text
    assert "Already watered today" in anon.post(path, data={"a": "done"}).text
    with TestClient(main.app) as c:
        c.post("/api/login", json={"username": "admin-test", "password": "password-123"})
        events = c.get(f"/api/plants/{pid}/events").json()
        assert [(e["kind"], e["action"], e["via"]) for e in events] == [("water", "done", "Quick link")]
        tasks = {t["kind"]: t for t in c.get(f"/api/plants/{pid}").json()["tasks"]}
        assert tasks["water"]["last_done"] == date.today().isoformat()
        assert tasks["mist"]["last_done"] is None  # a link only ever touches its own task
        # Snooze through a link, then turn the feature off and reset links.
        r = anon.post(tasks["mist"]["quick_links"]["snooze_3"].split("?")[0], data={"a": "snooze", "days": "3"})
        assert "snoozed 3 days" in r.text
        assert c.put("/api/settings", json={"feature_quick_links": False}).json()["feature_quick_links"] is False
        assert anon.get(path).status_code == 404 and anon.post(path, data={"a": "done"}).status_code == 404
        assert "quick_links" not in c.get(f"/api/plants/{pid}").json()["tasks"][0]
        c.put("/api/settings", json={"feature_quick_links": True})
        assert c.post("/api/quick-links/reset").json()["reset"] >= 2
        assert anon.get(path).status_code == 404
        new = c.get(f"/api/plants/{pid}").json()["tasks"][0]["quick_links"]["done"]
        assert new != links["done"]


def test_quick_link_guessing_is_rate_limited(tmp_path):
    auth._quick_failures.clear()
    with TestClient(main.app) as c:
        setup_admin(c)
    anon = TestClient(main.app)
    for i in range(20):
        assert anon.get(f"/q/guess{i:02d}guessguessguess").status_code == 404
    r = anon.get("/q/guess99guessguessguess")
    assert r.status_code == 429 and "retry-after" in r.headers
    auth._quick_failures.clear()
