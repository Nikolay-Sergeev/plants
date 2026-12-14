import os

import pytest

os.environ["PLANTS_DATA_DIR"] = "/tmp/plants-pytest-data"
os.environ["PLANTS_NOTIFY_WORKER"] = "false"
os.environ["PLANTS_BACKUP_WORKER"] = "false"
os.environ["PLANTS_WEATHER_OFFLINE"] = "true"

from app import auth, config, database  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "plants.db")
    monkeypatch.setattr(config, "PHOTOS_DIR", tmp_path / "photos")
    config.PHOTOS_DIR.mkdir()
    auth._login_failures.clear()
    auth._api_failures.clear()
    auth._api_calls.clear()
    auth._quick_failures.clear()
    database.init_db()
