from fastapi.testclient import TestClient

from app import main

from .helpers import PNG, setup_admin


def test_export_import_roundtrip(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        p = c.post("/api/plants", json={"name": "Keep me"}).json()
        c.post(f"/api/plants/{p['id']}/events", files={"photo": ("x.png", PNG, "image/png")})
        archived = c.post("/api/plants", json={"name": "Keep my memory"}).json()
        assert c.put(f"/api/plants/{archived['id']}/archive", json={"archived": True}).is_success
        backup = c.get("/api/export").json()
        assert backup["app"] == "plants" and backup["photos"]
        c.delete(f"/api/plants/{p['id']}")
        assert c.post("/api/import", json={"app": "nope"}).status_code == 400
        assert c.post("/api/import", json=backup).status_code == 200
    with TestClient(main.app) as c:
        assert c.post("/api/login", json={"username": "admin-test", "password": "password-123"}).status_code == 200
        names = [x["name"] for x in c.get("/api/plants").json()]
        assert "Keep me" in names
        photo = next(x for x in c.get("/api/plants").json() if x["name"] == "Keep me")["photo"]
        assert c.get(photo).status_code == 200
        assert [x["name"] for x in c.get("/api/plants?archived=true").json()] == ["Keep my memory"]
