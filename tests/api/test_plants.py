from fastapi.testclient import TestClient

from app import database, main, schedule

from .helpers import PNG, setup_admin


def test_batch_rooms_duplicate_and_photos(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        a = c.post("/api/plants", json={"name": "A", "room": "Kitchen"}).json()
        b = c.post("/api/plants", json={"name": "B", "room": "kitchen"}).json()
        assert a["room_id"] == b["room_id"]
        ids = [a["tasks"][0]["id"], b["tasks"][0]["id"]]
        assert c.post("/api/care/batch", json={"task_ids": ids, "action": "done"}).json()["count"] == 2
        assert all(c.get(f"/api/plants/{x['id']}").json()["tasks"][0]["days"] == 7 for x in (a, b))
        dup = c.post(f"/api/plants/{a['id']}/duplicate").json()
        assert dup["name"] == "A (copy)" and len(dup["tasks"]) == 1
        r = c.post(f"/api/plants/{a['id']}/events", files={"photo": ("x.png", PNG, "image/png")}, data={"note": "first"})
        assert r.status_code == 201
        assert c.get(f"/api/plants/{a['id']}").json()["photo"] == r.json()["photo"]
        assert c.get(r.json()["photo"]).status_code == 200
        bad = c.post(f"/api/plants/{a['id']}/events", files={"photo": ("x.png", b"not an image", "image/png")})
        assert bad.status_code == 400
        assert c.get("/api/photos/..%2Fplants.db").status_code == 404


def test_archiving_preserves_the_record_and_pauses_care(tmp_path):
    with TestClient(main.app) as c, TestClient(main.app) as anon:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Fern", "room": "Kitchen"}).json()
        path = f"/api/plants/{plant['id']}"
        task = plant["tasks"][0]
        quick = task["quick_links"]["done"]
        before_due = {item["task_id"] for item in c.get("/api/due").json()["items"]}
        assert task["id"] in before_due and anon.get(quick).status_code == 200
        assert c.post(path + "/events", data={"note": "A new leaf", "main": "true"},
                      files={"photo": ("fern.png", PNG, "image/png")}).status_code == 201
        history = c.get(path + "/events").json()
        photo = c.get(path).json()["photo"]

        token = c.post("/api/tokens", json={"name": "Plant automation"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert anon.put(path + "/archive", json={"archived": True}).status_code == 401
        archived = c.put(path + "/archive", json={"archived": True}).json()
        assert archived["archived_on"] == schedule.today().isoformat() and archived["next"] is None
        assert plant["id"] not in {p["id"] for p in c.get("/api/plants").json()}
        assert plant["id"] not in {p["id"] for p in c.get("/api/v1/plants", headers=headers).json()}
        assert [p["id"] for p in c.get("/api/plants?archived=true").json()] == [plant["id"]]
        assert {item["task_id"] for item in c.get("/api/due").json()["items"]} == before_due - {task["id"]}
        assert c.post(f"/api/v1/tasks/{task['id']}/skip", headers=headers, json={}).status_code == 409
        assert anon.post(quick, data={"a": "done"}).status_code == 409
        assert c.get(path + "/events").json() == history
        assert c.get("/api/journal").json()["items"][0]["note"] == "A new leaf"
        assert c.get(path).json()["photo"] == photo and c.get(photo).content == PNG

        restored = c.put(path + "/archive", json={"archived": False}).json()
        assert restored["archived_on"] is None and restored["next"]["id"] == task["id"]
        assert {item["task_id"] for item in c.get("/api/due").json()["items"]} == before_due
        assert c.get("/api/plants?archived=true").json() == []
        assert anon.post(quick, data={"a": "done"}).status_code == 200


# ---------------------------------------------------------------- browser push



def test_feature_toggles_and_care_suggestions(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        s = c.get("/api/settings").json()
        assert s["feature_growth_timeline"] and s["feature_quick_links"] and s["feature_care_suggestions"]
        s = c.put("/api/settings", json={"feature_growth_timeline": False}).json()
        assert s["feature_growth_timeline"] is False and s["feature_quick_links"] is True
        care = c.get("/api/care-suggestion", params={"species": "Sansevieria trifasciata"}).json()["care"]
        assert care["library_key"] == "snake-plant" and care["water_days"] == 14
        care = c.get("/api/care-suggestion", params={"species": "Anthurium andraeanum", "family": "Araceae"}).json()["care"]
        assert care["match"] == "group" and care["water_days"] == 7 and care["fertilize_days"] == 30
        assert c.get("/api/care-suggestion", params={"species": "Quercus robur", "family": "Fagaceae"}).json()["care"] is None
        c.post("/api/users", json={"username": "member-test", "password": "password-123"})
    with TestClient(main.app) as m:
        m.post("/api/login", json={"username": "member-test", "password": "password-123"})
        assert m.put("/api/settings", json={"feature_quick_links": False}).status_code == 403
        assert m.post("/api/quick-links/reset").status_code == 403


def test_plant_info_roundtrip_toggle_duplicate_backup_and_migration(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        plant = c.post('/api/plants', json={'name': 'Orchid', 'info': 'Grocery hybrid', 'notes': 'Old care note'}).json()
        pid = plant['id']
        assert plant['info'] == 'Grocery hybrid'
        tok = c.post('/api/tokens', json={'name': 'Info updater'}).json()['token']
        h = {'Authorization': f'Bearer {tok}'}
        assert c.patch(f'/api/v1/plants/{pid}', headers=h, json={'info': '  Bright indirect light  '}).json()['info'] == 'Bright indirect light'
        assert c.get(f'/api/plants/{pid}').json()['notes'] == 'Old care note'
        assert c.patch(f'/api/v1/plants/{pid}', headers=h, json={'info': 'x' * 4001}).status_code == 422
        assert c.put('/api/settings', json={'feature_plant_info': False}).json()['feature_plant_info'] is False
        assert c.get(f'/api/plants/{pid}').json()['info'] == 'Bright indirect light'
        dup = c.post(f'/api/plants/{pid}/duplicate').json()
        assert dup['info'] == 'Bright indirect light'
        backup = c.get('/api/export').json()
        assert any(row['id'] == pid and row['info'] == 'Bright indirect light' for row in backup['tables']['plants'])
        assert c.patch(f'/api/v1/plants/{pid}', headers=h, json={'info': ''}).json()['info'] == ''
    with database.db() as db:
        db.execute('ALTER TABLE plants RENAME TO plants_with_info')
        db.execute('CREATE TABLE plants AS SELECT id, name, species, room_id, acquired, pot_size, pot_material, light, notes, care_source, outdoor, photo, created_by, created_at, updated_at FROM plants_with_info')
        db.execute('DROP TABLE plants_with_info')
    database.init_db()
    with database.db() as db:
        assert 'info' in {r[1] for r in db.execute('PRAGMA table_info(plants)')}
        migrated = db.execute('SELECT info, archived_on FROM plants WHERE id=?', (pid,)).fetchone()
        assert migrated['info'] == '' and migrated['archived_on'] is None


def test_rename_preserves_hidden_info(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        plant = c.post("/api/plants", json={"name": "Fern", "info": "Gift"}).json()
        url = f"/api/plants/{plant['id']}"
        assert c.put("/api/settings", json={"feature_plant_info": False}).is_success
        assert c.put(url, json={"name": "Kitchen fern"}).is_success
        assert c.get(url).json()["info"] == "Gift"
        assert c.put(url, json={"name": "Kitchen fern", "info": ""}).json()["info"] == ""


def test_patch_rejects_null_text_but_allows_clearing_optional_fields(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        token = c.post("/api/tokens", json={"name": "Editor"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        plant = c.post("/api/plants", json={
            "name": "Fern", "notes": "Keep", "room": "Hall", "acquired": "2025-01-01",
        }).json()
        url = f"/api/v1/plants/{plant['id']}"
        for field in ("name", "species", "notes", "info", "care_source", "pot_size", "pot_material", "light"):
            assert c.patch(url, headers=headers, json={field: None}).status_code == 422
        result = c.patch(url, headers=headers, json={"room_id": None, "acquired": None}).json()
        assert result["room_id"] is None and result["acquired"] is None
        assert result["notes"] == "Keep"


def test_plant_name_required_and_long_copy_editable(tmp_path):
    with TestClient(main.app) as c:
        setup_admin(c)
        assert c.post("/api/plants", json={"name": " \t "}).status_code == 422
        plant = c.post("/api/plants", json={"name": "a" * 80}).json()
        copy = c.post(f"/api/plants/{plant['id']}/duplicate").json()
        assert copy["name"] == "a" * 73 + " (copy)"
        body = {"name": copy["name"], "notes": "Edited"}
        assert c.put(f"/api/plants/{copy['id']}", json=body).json()["notes"] == "Edited"
