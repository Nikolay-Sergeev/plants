import os
import subprocess
import time

import httpx2
from playwright.sync_api import expect

PORT = 8775


def start_server(data_dir, port, extra=None):
    env = {**os.environ, "PLANTS_DATA_DIR": str(data_dir), "PLANTS_NOTIFY_WORKER": "false", "PLANTS_BACKUP_WORKER": "false",
           "PLANTS_WEATHER_OFFLINE": "true", **(extra or {})}
    proc = subprocess.Popen(["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], env=env)
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx2.get(url + "/api/status").status_code == 200:
                break
        except httpx2.HTTPError:
            pass
        time.sleep(0.1)
    return proc, url


def sign_in(page, url):
    page.goto(url)
    page.wait_for_load_state("networkidle")
    page.locator("[name=username]").fill("admin-test")
    page.locator("[name=password]").fill("password-123")
    if page.get_by_role("heading", name="Set up Plants").count():
        page.get_by_role("button", name="Create administrator").click()
    else:
        page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
