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


def test_bad_photo_does_not_replace_live_data():
    with TestClient(main.app, raise_server_exceptions=False) as c:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Original"}).json()
        c.post(f"/api/plants/{plant['id']}/events", files={"photo": ("x.png", PNG, "image/png")})
        backup = c.get("/api/export").json()
        filename, = backup["photos"]
        c.post("/api/plants", json={"name": "After backup"})
        for photos in ({}, {filename: "invalid!"}, {filename: "bm90IGEgcGhvdG8="}):
            response = c.post("/api/import", json={**backup, "photos": photos})
            assert response.status_code == 400
            live = c.get("/api/export").json()
            assert live["photos"] == backup["photos"]
            assert "After backup" in [p["name"] for p in live["tables"]["plants"]]


def test_database_failure_removes_staged_photos_and_preserves_originals():
    import base64

    from app import config

    with TestClient(main.app) as c:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Original"}).json()
        c.post(f"/api/plants/{plant['id']}/events", files={"photo": ("x.png", PNG, "image/png")})
        backup = c.get("/api/export").json()
        filename, = backup["photos"]
        backup["photos"][filename] = base64.b64encode(PNG + b"changed").decode()
        backup["tables"]["plants"].append(backup["tables"]["plants"][0])
        assert c.post("/api/import", json=backup).status_code == 400
        assert list(config.PHOTOS_DIR.iterdir()) == [config.PHOTOS_DIR / filename]
        assert (config.PHOTOS_DIR / filename).read_bytes() == PNG
        assert c.get("/api/export").status_code == 200


def test_storage_failure_leaves_current_records_in_place(monkeypatch):
    from pathlib import Path

    from app import config

    with TestClient(main.app, raise_server_exceptions=False) as c:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Original"}).json()
        c.post(f"/api/plants/{plant['id']}/events", files={"photo": ("x.png", PNG, "image/png")})
        backup = c.get("/api/export").json()
        assert c.delete(f"/api/plants/{plant['id']}").is_success
        original_open = Path.open

        def fail_write(path, mode="r", *args, **kwargs):
            if path.parent == config.PHOTOS_DIR and mode == "xb":
                raise OSError("No space left")
            return original_open(path, mode, *args, **kwargs)

        monkeypatch.setattr(Path, "open", fail_write)
        assert c.post("/api/import", json=backup).status_code == 500
        assert c.get(f"/api/plants/{plant['id']}").status_code == 404
        assert c.get("/api/export").status_code == 200
