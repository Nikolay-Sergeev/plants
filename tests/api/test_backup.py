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
        backup.pop("sha256")  # Exercise legacy files without a checksum.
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
        backup.pop("sha256")  # Exercise legacy files without a checksum.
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


def test_photo_audit_and_incomplete_export_are_non_destructive():
    from app import config

    with TestClient(main.app) as c:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Fern"}).json()
        c.post(f"/api/plants/{plant['id']}/events", files={"photo": ("x.png", PNG, "image/png")})
        name, = c.get("/api/export").json()["photos"]
        path = config.PHOTOS_DIR / name
        orphan = path.with_name("a" * 32 + ".png")
        path.rename(orphan)
        assert c.get("/api/export").status_code == 409
        assert c.get("/api/backup/photos").json() == {"missing": [name], "invalid": [], "unreferenced": [orphan.name]}
        path.write_bytes(b"bad")
        assert c.get("/api/export").status_code == 409
        assert c.get("/api/backup/photos").json()["invalid"] == [name]
        assert orphan.read_bytes() == PNG and path.read_bytes() == b"bad"


def test_daily_rotation_and_failed_verification(tmp_path, monkeypatch):
    import json
    from datetime import date, timedelta

    import pytest

    from app.services import snapshots

    with TestClient(main.app) as c:
        setup_admin(c)
        day = date(2026, 12, 1)
        snapshots.save_daily(day)
        manual = snapshots.directory() / "manual.json"
        manual.write_text("manual")
        for i in range(8):
            snapshots.save_daily(day + timedelta(days=i))
        copies = snapshots.snapshots()
        assert len(copies) == 7 and copies[0].name == "plants-2026-12-02.json"
        assert manual.read_text() == "manual"
        assert c.get("/api/backup/status").json()["latest"] == "2026-12-08"
        assert c.post("/api/import", json=json.loads(copies[-1].read_text())).is_success

        def fail_check(data):
            raise ValueError("Simulated verification error")

        monkeypatch.setattr(snapshots, "verify_backup", fail_check)
        with pytest.raises(ValueError):
            snapshots.save_daily(day + timedelta(days=8))
        assert set(snapshots.directory().iterdir()) == {*copies, manual}


def test_changed_backup_fails_checksum_before_restore():
    with TestClient(main.app) as c:
        setup_admin(c)
        backup = c.get("/api/export").json()
        backup["tables"]["plants"][0]["name"] = "Changed"
        result = c.post("/api/import", json=backup)
        assert result.status_code == 400
        assert "checksum" in result.json()["detail"]
        assert c.get("/api/plants").json()[0]["name"] != "Changed"
