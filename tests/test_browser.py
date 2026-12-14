import json
import os
import re
import subprocess
import time
from datetime import date, timedelta

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

PORT = 8775


@pytest.fixture(scope="module")
def app_url(tmp_path_factory):
    env = {**os.environ, "PLANTS_DATA_DIR": str(tmp_path_factory.mktemp("browser")),
           "PLANTS_NOTIFY_WORKER": "false", "PLANTS_WEATHER_OFFLINE": "true"}
    proc = subprocess.Popen(["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)], env=env)
    url = f"http://127.0.0.1:{PORT}"
    for _ in range(80):
        try:
            if httpx.get(url + "/api/status").status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    yield url
    proc.terminate()
    proc.wait(timeout=5)


def start_server(data_dir, port, extra=None):
    env = {**os.environ, "PLANTS_DATA_DIR": str(data_dir), "PLANTS_NOTIFY_WORKER": "false",
           "PLANTS_WEATHER_OFFLINE": "true", **(extra or {})}
    proc = subprocess.Popen(["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], env=env)
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if httpx.get(url + "/api/status").status_code == 200:
                break
        except httpx.HTTPError:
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


def test_journal_groups_events_by_day_across_pages(tmp_path):
    proc, url = start_server(tmp_path, PORT + 3)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            sign_in(page, url)
            fern = page.request.post(f"{url}/api/plants", data={"name": "Fern"})
            assert fern.ok
            notes = f"{url}/api/plants/{fern.json()['id']}/events"
            assert page.request.post(notes, form={"date": "2000-09-22", "note": "A different day"}).ok
            for number in range(31):
                assert page.request.post(notes, form={"date": "2000-09-23", "note": f"Observation {number}"}).ok

            page.get_by_role("link", name="Journal", exact=True).click()
            day = page.get_by_role("region", name=re.compile(r"^Saturday,? 23 September 2000$"))
            expect(day.get_by_text("Observation 30", exact=True)).to_be_visible()
            expect(page.get_by_text("Observation 0", exact=True)).to_have_count(0)
            page.get_by_role("button", name="Load older entries").click()
            expect(day).to_have_count(1)
            expect(day.get_by_text("Observation 0", exact=True)).to_be_visible()
            other_day = page.get_by_role("region", name=re.compile(r"^Friday,? 22 September 2000$"))
            expect(other_day.get_by_text("A different day", exact=True)).to_be_visible()
            expect(day.get_by_text("A different day", exact=True)).to_have_count(0)
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_move_plant_to_graveyard_and_restore(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        sign_in(page, app_url)
        name = "Memorial fern"
        plant = page.request.post(f"{app_url}/api/plants", data={"name": name})
        assert plant.ok
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("link", name="Graveyard", exact=True).click()
        expect(page.get_by_text("The graveyard is empty.")).to_be_visible()
        page.get_by_role("link", name="All plants").click()
        page.get_by_role("link", name=re.compile(name)).click()

        plant_actions = page.get_by_role("button", name="Plant actions")
        dialog = page.get_by_role("dialog")
        plant_actions.click()
        move = dialog.get_by_role("button", name="Move to graveyard")
        move.click()
        dialog.get_by_role("button", name="Cancel").click()
        expect(page.get_by_role("heading", name="Care tasks")).to_be_visible()
        expect(plant_actions).to_be_focused()
        plant_actions.click()
        move.click()
        dialog.get_by_role("button", name="Move to graveyard").click()
        expect(page.get_by_role("heading", name="Graveyard")).to_be_visible()
        page.get_by_role("link", name=re.compile(name)).click()
        expect(page.get_by_text("In the graveyard")).to_be_visible()
        expect(page.get_by_role("heading", name="Timeline")).to_be_visible()
        expect(page.get_by_role("heading", name="Care tasks")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth") <= 390

        page.get_by_role("button", name="Restore plant").click()
        dialog.get_by_role("button", name="Restore plant").click()
        expect(page.get_by_role("heading", name="Care tasks")).to_be_visible()
        page.get_by_role("link", name="All plants").click()
        expect(page.get_by_role("link", name=re.compile(name))).to_be_visible()


@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844), (280, 650)])
def test_core_flow_and_layout(app_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, app_url)
        last = (date.today() - timedelta(days=10)).isoformat()
        page.evaluate("""async ([lastDate, w]) => { const last=[lastDate, w];
            const r = await fetch('/api/plants', {method:'POST', headers:{'Content-Type':'application/json'},
              body: JSON.stringify({name:'Browser fern '+last[1], room:'Bathroom', tasks:[{kind:'water', interval_days:3, last_done:lastDate}]})});
            if (!r.ok) throw new Error('seed failed ' + r.status);
        }""", [last, str(width)])
        page.reload()
        row = page.locator(".due", has_text=f"Browser fern {width}").first
        expect(row).to_be_visible()
        expect(row).to_contain_text("overdue")
        # touch targets on phones
        box = row.get_by_role("button", name="Done").bounding_box()
        assert width > 650 or box["height"] >= 44
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        expect(row.get_by_role("checkbox")).to_have_count(0)
        row.get_by_role("button", name=f"More actions for Browser fern {width}").click()
        actions = page.get_by_role("dialog", name=f"Browser fern {width}")
        expect(actions.get_by_role("button", name="Skip this check")).to_be_visible()
        actions.get_by_role("button", name="Snooze", exact=True).click()
        expect(page.get_by_role("dialog", name="Snooze")).to_be_visible()
        page.keyboard.press("Escape")
        row.get_by_role("button", name="Done").click()
        expect(row.locator(".due-confirm")).to_be_visible()
        assert page.locator(".timeline").count() == 0
        expect(row).to_contain_text("overdue")
        row.get_by_role("button", name="Cancel").click()
        expect(row.locator(".due-confirm")).to_be_hidden()
        row.get_by_role("button", name="Done").click()
        page.screenshot(path=f"/tmp/plants-done-confirm-{width}.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        row.get_by_role("button", name="Yes, log").click()
        expect(page.locator(".toast")).to_contain_text("Logged")
        if width < 768:
            expect(row).to_be_hidden()
            page.get_by_text("Next 7 days", exact=True).click()
        else:
            expect(row).to_be_visible()
        expect(page.locator(".due", has_text=f"Browser fern {width}")).to_contain_text("In 3 days")
        # Batch Done also waits for a second, explicit tap.
        page.get_by_role("button", name="Select tasks", exact=True).click()
        page.locator(".due", has_text=f"Browser fern {width}").first.locator("[data-select]").check()
        page.locator("[data-batch=done]").click()
        expect(page.locator(".batch-confirm")).to_be_visible()
        expect(page.locator(".due", has_text=f"Browser fern {width}").first).to_contain_text("In 3 days")
        page.locator("[data-batch-cancel]").click()
        expect(page.locator(".batch-confirm")).to_be_hidden()
        page.get_by_role("button", name="Cancel selection").click()
        # plants list and detail
        page.get_by_role("link", name="Plants", exact=True).click()
        page.locator(".plant-card", has_text=f"Browser fern {width}").first.click()
        expect(page.get_by_role("heading", name=f"Browser fern {width}")).to_be_visible()
        expect(page.locator(".timeline")).to_contain_text("Water · Done")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        # add from the starter library
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        page.locator("#lib option").nth(3).wait_for(state="attached")
        page.select_option("#lib", "snake-plant")
        expect(page.locator("#f-species")).to_have_value("Dracaena trifasciata")
        if width < 650:
            assert page.evaluate("getComputedStyle(document.querySelector('#f-name')).fontSize") == "16px"
        page.locator("#f-name").fill(f"Snake {width}")
        page.get_by_role("button", name="Add plant").last.click()
        expect(page.get_by_role("heading", name=f"Snake {width}")).to_be_visible()
        expect(page.locator(".notes")).to_contain_text("overwater")
        expect(page.get_by_role("heading", name="Plant details")).to_be_visible()
        expect(page.get_by_role("heading", name="Info", exact=True)).to_have_count(0)
        plant_actions = page.get_by_role("button", name="Plant actions")
        plant_actions.click()
        page.get_by_role("button", name="Edit plant", exact=True).click()
        page.locator("#f-info").fill("Bright indirect light; keep out of hot sun.")
        page.get_by_role("button", name="Save", exact=True).click()
        expect(page.get_by_role("heading", name="Info", exact=True).locator(".."))\
            .to_contain_text("Bright indirect light; keep out of hot sun.")
        plant_actions.click()
        page.get_by_role("button", name="Edit plant", exact=True).click()
        expect(page.locator("#f-info")).to_have_value("Bright indirect light; keep out of hot sun.")
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.screenshot(path=f"/tmp/plants-info-{width}.png", full_page=True)
        # settings renders, weather card handles offline
        page.get_by_role("link", name="Settings", exact=True).click()
        expect(page.get_by_text("Weather location", exact=True)).to_be_visible()
        if width < 768:
            expect(page.get_by_role("button", name="Send test", exact=True)).to_be_hidden()
        else:
            expect(page.get_by_role("button", name="Send test", exact=True)).to_be_visible()
        # push section explains why it's off when the server has no VAPID keys
        if width < 768:
            page.get_by_text("Push notifications", exact=True).click()
        expect(page.locator("#push-status")).to_contain_text("isn't set up on the server")
        expect(page.locator("#push-on")).to_be_disabled()
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.get_by_role("link", name="Today").click()
        expect(page.locator("#weather")).to_be_visible()
        assert not errors, errors
        browser.close()


@pytest.fixture(scope="module")
def push_url(tmp_path_factory):
    from app import vapid

    public, private = vapid.generate()
    proc, url = start_server(tmp_path_factory.mktemp("push"), PORT + 1,
                             {"PLANTS_VAPID_PUBLIC_KEY": public, "PLANTS_VAPID_PRIVATE_KEY": private})
    yield url
    proc.terminate()
    proc.wait(timeout=5)


@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844)])
def test_push_toggle_and_service_worker_notification(push_url, tmp_path, width, height):
    # Full Chromium in a persistent profile: the headless shell and incognito contexts have no push.
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(tmp_path / "profile"),
            channel="chromium",
            viewport={"width": width, "height": height},
        )
        ctx.grant_permissions(["notifications"], origin=push_url)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, push_url)
        page.get_by_role("link", name="Settings", exact=True).click()
        if width < 768:
            page.get_by_text("Push notifications", exact=True).click()
        expect(page.locator("#push-status")).to_contain_text("Off for this device")
        expect(page.locator("#push-on")).to_be_enabled()
        toggle = page.locator("label.toggle", has=page.locator("#push-on")).bounding_box()
        assert width > 650 or toggle["height"] >= 44
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        # Observe the real showNotification() result before the host can dismiss the notification.
        page.wait_for_function("navigator.serviceWorker.controller?.state === 'activated'")
        worker, = ctx.service_workers
        worker.evaluate("""() => {
            const registration = self.registration;
            const show = registration.showNotification.bind(registration);
            self.notificationShown = new Promise(resolve => {
                registration.showNotification = (title, options) => {
                    const result = show(title, options);
                    result.then(
                        () => resolve({title, body: options.body, tag: options.tag, url: options.data?.url}),
                        error => resolve({error: String(error)}),
                    );
                    return result;
                };
            });
        }""")

        cdp = ctx.new_cdp_session(page)
        regs = []
        cdp.on("ServiceWorker.workerRegistrationUpdated", lambda e: regs.extend(e["registrations"]))
        cdp.send("ServiceWorker.enable")
        for _ in range(50):
            if regs:
                break
            page.wait_for_timeout(100)
        reg_id = next(r["registrationId"] for r in regs if not r["isDeleted"] and r["scopeURL"] == push_url + "/")
        message = {
            "title": "Plants: 1 plant to check",
            "body": "Water check: Fern - due today",
            "tag": "plants-due",
            "url": "/#/",
        }
        cdp.send("ServiceWorker.deliverPushMessage", {
            "origin": push_url, "registrationId": reg_id, "data": json.dumps(message),
        })
        shown = worker.evaluate("""() => Promise.race([
            self.notificationShown,
            new Promise(resolve => setTimeout(() => resolve({error: "No notification shown"}), 5000)),
        ])""")
        assert shown == message
        assert not errors, errors
        ctx.close()


@pytest.fixture(scope="module")
def identify_url(tmp_path_factory):
    proc, url = start_server(tmp_path_factory.mktemp("identify"), PORT + 2,
                             {"PLANTS_PLANTNET_API_KEY": "test-key"})
    yield url
    proc.terminate()
    proc.wait(timeout=5)


@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844)])
def test_identify_from_photo(identify_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def handle_identify(route):
            if route.request.method == "POST":
                route.fulfill(status=200, content_type="application/json", body=json.dumps({"suggestions": [
                    {"scientific": "Monstera deliciosa", "common": "Swiss cheese plant", "score": 91},
                    {"scientific": "Epipremnum aureum", "common": "Golden pothos", "score": 44},
                ]}))
            else:
                route.fallback()

        page.route("**/api/identify", handle_identify)
        sign_in(page, identify_url)
        # the add/edit form offers identification when the server has a key
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        page.locator("#lib option").nth(3).wait_for(state="attached")
        expect(page.locator("#id-photo")).to_be_visible()
        expect(page.get_by_role("button", name="Identify", exact=True)).to_be_disabled()
        page.locator("#id-photo").set_input_files(
            {"name": "plant.png", "mimeType": "image/png", "buffer": b"\x89PNG\r\n\x1a\n" + b"\x00" * 64})
        go = page.get_by_role("button", name="Identify", exact=True)
        expect(go).to_be_enabled()
        if width < 650:
            assert go.bounding_box()["height"] >= 34
        go.click()
        page.get_by_role("button", name=re.compile("Swiss cheese plant")).click()
        expect(page.locator("#f-species")).to_have_value("Monstera deliciosa")
        expect(page.locator("#f-name")).to_have_value("Swiss cheese plant")
        expect(page.locator("#id-hint")).to_contain_text("Filled from Monstera deliciosa")
        # a name already typed in is kept
        page.locator("#f-name").fill("Kitchen monstera")
        page.locator("#id-photo").set_input_files(
            {"name": "plant.png", "mimeType": "image/png", "buffer": b"\x89PNG\r\n\x1a\n" + b"\x00" * 64})
        page.get_by_role("button", name="Identify", exact=True).click()
        page.get_by_role("button", name=re.compile("Golden pothos")).click()
        expect(page.locator("#f-species")).to_have_value("Epipremnum aureum")
        expect(page.locator("#f-name")).to_have_value("Kitchen monstera")
        # an identification failure shows the reason in place
        page.unroute("**/api/identify")
        page.route("**/api/identify", lambda route: route.fulfill(
            status=429, content_type="application/json",
            body=json.dumps({"detail": "The Pl@ntNet daily identification limit was reached. The free plan resets each day."}))
            if route.request.method == "POST" else route.fallback())
        page.locator("#id-photo").set_input_files(
            {"name": "plant.png", "mimeType": "image/png", "buffer": b"\x89PNG\r\n\x1a\n" + b"\x00" * 64})
        page.get_by_role("button", name="Identify", exact=True).click()
        expect(page.locator("#id-hint")).to_contain_text("daily identification limit")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors, errors
        browser.close()


@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844)])
def test_identify_without_key_explains_itself(app_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, app_url)
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        page.locator("#lib option").nth(3).wait_for(state="attached")
        expect(page.locator("#id-photo")).to_have_count(0)
        expect(page.locator("#id-hint")).to_contain_text("isn't set up on this server")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors, errors
        browser.close()


@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844), (280, 650)])
def test_quick_link_growth_and_snooze_ui(app_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        sign_in(page, app_url)
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        pid = page.evaluate("""async (png) => {
            const r = await fetch('/api/plants', {method:'POST', headers:{'Content-Type':'application/json'},
              body: JSON.stringify({name:'Growth test ' + Math.random().toString(36).slice(2, 7),
                tasks:[{kind:'water', interval_days:7}, {kind:'rotate', interval_days:7}]})});
            const plant = await r.json();
            const bytes = Uint8Array.from(atob(png), (ch) => ch.charCodeAt(0));
            for (const d of ['2026-01-05', '2026-03-01']) {
              const fd = new FormData(); fd.append('photo', new Blob([bytes], {type:'image/png'}), 'p.png'); fd.append('date', d);
              await fetch(`/api/plants/${plant.id}/events`, {method:'POST', body: fd});
            }
            return plant.id; }""", png)
        page.goto(f"{app_url}/#/plant/{pid}")
        growth = page.locator("#growth")
        expect(growth).to_be_visible()
        expect(growth.locator(".growth-item")).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        expect(growth.locator(".growth-item").first).to_contain_text("First photo")
        growth.locator(".growth-item").nth(1).click()
        expect(page.locator("#gv-body")).to_contain_text("2 of 2")
        page.keyboard.press("Escape")
        # Snooze the whole plant, then unsnooze one task.
        page.get_by_role("button", name="Plant actions").click()
        page.get_by_role("button", name="Snooze all due tasks").click()
        page.get_by_role("button", name="3 days").click()
        expect(page.locator(".badge.snoozed")).to_have_count(2)
        water_actions = page.get_by_role("button", name="Task actions for Water", exact=True)
        water_actions.click()
        page.get_by_role("button", name="Unsnooze").click()
        expect(page.locator(".badge.snoozed")).to_have_count(1)
        # A quick link logs care in a browser that isn't signed in.
        page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=app_url)
        water_actions.click()
        page.get_by_role("button", name="Copy quick link").click()
        expect(page.get_by_role("status")).to_contain_text("Quick link copied")
        link = page.evaluate("navigator.clipboard.readText()")
        anon = browser.new_page(viewport={"width": width, "height": height})
        anon.goto(link)
        expect(anon.locator("main")).to_contain_text("Logged: watered today")
        events = page.evaluate(f"async () => (await (await fetch('/api/plants/{pid}/events')).json()).filter((e) => e.via === 'Quick link').length")
        assert events == 1
        # Turning the growth timeline off hides it.
        page.evaluate("async () => fetch('/api/settings', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify({feature_growth_timeline:false})})")
        page.reload()
        page.wait_for_load_state("networkidle")
        expect(page.locator("#growth")).to_have_count(0)
        page.evaluate("async () => fetch('/api/settings', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify({feature_growth_timeline:true})})")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert errors == []
        browser.close()

@pytest.mark.parametrize("width,height", [(1920, 1080), (390, 844)])
def test_api_token_sign_in_ui(app_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        sign_in(page, app_url)
        page.get_by_role("link", name="Settings", exact=True).click()
        token = page.evaluate("""async () => {
            const response = await fetch('/api/tokens', {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name: 'Browser sign-in test'})
            });
            return (await response.json()).token;
        }""")
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("button", name="Use API token")).to_have_count(0)
        expect(page.locator("#token")).to_have_count(0)
        expect(page.locator("#username")).to_be_visible()
        expect(page.locator("#password")).to_be_visible()
        assert "token" not in page.locator("#auth-form").inner_text().lower()
        assert "token" not in page.locator("#auth-form").evaluate("el => el.outerHTML").lower()
        page.screenshot(path=f"/tmp/plants-v031-login-{width}.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.locator("#username").fill("")
        page.locator("#password").fill(token)
        page.locator("#auth-form button[type=submit]").click()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        # A token session is limited: no Settings tab, and the badge says so.
        expect(page.get_by_role("link", name="Settings", exact=True)).to_have_count(0)
        expect(page.locator("#user-badge")).to_contain_text("(token)")
        page.goto(f"{app_url}/#/settings")
        expect(page.locator("#view")).to_contain_text("signed in with an API token")
        page.screenshot(path=f"/tmp/plants-v033-token-limited-{width}.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.get_by_role("button", name="Sign out").click()
        page.locator("#username").fill("admin-test")
        page.locator("#password").fill("password-123")
        page.locator("#auth-form button[type=submit]").click()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        page.get_by_role("link", name="Settings", exact=True).click()
        if width < 768:
            page.get_by_text("Features", exact=True).click()
        page.locator('[data-feature="token_login"]').uncheck()
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("button", name="Use API token")).to_have_count(0)
        page.locator("#username").fill("")
        page.locator("#password").fill(token)
        page.locator("#auth-form button[type=submit]").click()
        expect(page.locator("#auth-error")).to_contain_text("Invalid sign-in credentials")
        page.locator("#username").fill("admin-test")
        page.locator("#password").fill("password-123")
        page.locator("#auth-form button[type=submit]").click()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        page.get_by_role("link", name="Settings", exact=True).click()
        if width < 768:
            page.get_by_text("Features", exact=True).click()
        page.locator('[data-feature="token_login"]').check()
        browser.close()


def test_disclosure_defaults_follow_viewport(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        sign_in(page, app_url)
        weather = page.locator("details#weather")
        expect(weather).to_have_js_property("open", False)

        page.set_viewport_size({"width": 768, "height": 1024})
        expect(weather).to_have_js_property("open", True)
        page.get_by_role("link", name="Settings", exact=True).click()
        app_name = page.get_by_role("textbox", name="App name")
        notifications = page.get_by_role("button", name="Send test", exact=True)
        expect(app_name).to_be_visible()
        expect(notifications).to_be_visible()
        app_name.fill("Unsaved app name")

        page.set_viewport_size({"width": 390, "height": 844})
        expect(app_name).to_be_hidden()
        expect(notifications).to_be_hidden()
        page.get_by_text("General", exact=True).click()
        expect(app_name).to_have_value("Unsaved app name")
        browser.close()


def test_settings_recovers_from_a_failed_notifications_request(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        sign_in(page, app_url)
        page.route("**/api/notifications", lambda route: route.abort("blockedbyclient"))
        page.get_by_role("link", name="Settings", exact=True).click()
        name = page.get_by_role("textbox", name="App name")
        expect(name).to_be_visible()
        expect(page.get_by_text("Notification settings could not be loaded.")).to_be_visible()
        name.fill("Unsaved app name")

        page.unroute("**/api/notifications")
        page.get_by_role("button", name="Try again", exact=True).click()
        expect(page.get_by_label("Apprise URLs")).to_be_visible()
        expect(name).to_have_value("Unsaved app name")
        browser.close()


def test_weather_forecast_displays_conditions_and_missing_values(app_url):
    forecast = {
        "configured": True, "location": "Test City, Test Region",
        "current": {"temperature": 23.4, "code": 0, "summary": "Clear",
                    "humidity": 25, "wind": 16, "precipitation": 0, "is_day": 0},
        "daily": [
            {"short": "Today", "code": 0, "summary": "Clear", "low": 14, "high": 25, "precip_probability": 0},
            {"short": "Sat", "code": 61, "summary": "Light rain", "low": None, "high": 22,
             "precip_probability": 65, "precip": 5},
            {"short": "Sun", "code": 3, "summary": "Cloudy", "low": 9, "high": 18, "precip_probability": 0},
            {"short": "Mon", "code": 2, "summary": "Partly cloudy", "low": 10, "high": 22},
            {"short": "Tue", "code": 45, "summary": "Fog", "low": 7, "high": 10},
        ],
        "rain_total": 5,
        "hint": "Dry air; ferns and tropicals may want misting.",
        "units": {"temperature": "°C", "precipitation": "mm", "wind": "km/h"},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.route("**/api/weather", lambda route: route.fulfill(json=forecast))
        sign_in(page, app_url)
        weather = page.locator("#weather")
        expect(weather.locator("summary")).to_contain_text("23°C · Clear")
        expect(weather.get_by_role("heading", name="5-day forecast")).to_be_hidden()
        weather.locator("summary").click()
        expect(weather.get_by_role("heading", name="Test City")).to_be_visible()
        expect(weather.get_by_text("High 25° · Low 14°")).to_be_visible()
        expect(weather.locator(".wx-current-symbol .wx-night")).to_be_visible()
        expect(weather.get_by_role("listitem").filter(has_text="Today").locator(".wx-clear")).to_be_visible()
        expect(weather.get_by_role("listitem")).to_have_count(5)
        saturday = weather.get_by_role("listitem").filter(has_text="Sat")
        expect(saturday).to_contain_text("65% chance of precipitation")
        expect(saturday).to_contain_text("Low —")
        expect(weather.get_by_text("Rain over 5 days · 5 mm")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844)])
def test_sign_in_does_not_wait_for_weather(app_url, width, height):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(app_url)
        page.locator("#auth-form").wait_for()
        page.locator("#username").fill("admin-test")
        page.locator("#password").fill("password-123")
        login = []
        weather = []
        page.route("**/api/login", lambda route: login.append(route))
        page.route("**/api/weather", lambda route: weather.append(route))
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("button", name="Signing in...")).to_be_disabled()
        assert len(login) == 1
        login[0].continue_()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        expect(page.locator("#auth-form")).to_have_count(0)
        expect(page.locator("#weather")).to_contain_text("Loading weather...")
        expect(page.locator(".due").first).to_be_visible()
        page.screenshot(path=f"/tmp/plants-fast-login-{width}.png", full_page=True)
        assert len(weather) == 1
        weather[0].fulfill(status=200, content_type="application/json", body=json.dumps({
            "configured": True, "location": "Test weather", "error": "Weather arrived separately"}))
        expect(page.locator("#weather")).to_contain_text("Weather arrived separately")
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        browser.close()


def test_late_weather_cannot_replace_another_route_or_newer_render(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        weather = []
        page.route("**/api/weather", lambda route: weather.append(route))
        sign_in(page, app_url)
        assert len(weather) == 1
        page.get_by_role("link", name="Plants", exact=True).click()
        expect(page.get_by_role("heading", name="Plants", exact=True)).to_be_visible()
        weather[0].fulfill(status=200, content_type="application/json", body=json.dumps({
            "configured": True, "location": "Old route", "error": "Old weather"}))
        expect(page.locator("#weather")).to_have_count(0)
        plant = page.request.post(f"{app_url}/api/plants", data={
            "name": "Weather race fern", "tasks": [{"kind": "water", "interval_days": 5}],
        })
        assert plant.ok
        page.get_by_role("link", name="Today", exact=True).click()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        expect(page.locator("#weather")).to_contain_text("Loading weather...")
        task = page.locator(".due", has_text="Weather race fern")
        task.get_by_role("button", name="Done", exact=True).click()
        task.get_by_role("button", name="Yes, log", exact=True).click()
        expect(task).to_contain_text("In 5 days")
        assert len(weather) == 3
        weather[2].fulfill(status=200, content_type="application/json", body=json.dumps({
            "configured": True, "location": "Newest", "error": "Newest weather"}))
        expect(page.locator("#weather")).to_contain_text("Newest weather")
        weather[1].fulfill(status=200, content_type="application/json", body=json.dumps({
            "configured": True, "location": "Older", "error": "Older weather"}))
        # Give the older response a full browser turn, then inspect the region.
        page.wait_for_function("document.querySelector('#weather').textContent.includes('Newest weather')")
        expect(page.locator("#weather")).not_to_contain_text("Older weather")
        browser.close()


def test_sign_in_failure_restores_submit_button(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(app_url)
        page.locator("#auth-form").wait_for()
        page.locator("#username").fill("admin-test")
        page.locator("#password").fill("wrong-password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.locator("#auth-error")).to_contain_text("Invalid sign-in credentials")
        expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_enabled()
        browser.close()


def test_installed_shell_can_retry_after_offline_launch(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context()
        page = context.new_page()
        sign_in(page, app_url)
        page.wait_for_function("navigator.serviceWorker.controller !== null")

        context.set_offline(True)
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Can't reach Plants")).to_be_visible()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_have_count(0)
        expect(page.get_by_role("link", name="Open sign-in")).to_be_visible()

        context.set_offline(False)
        page.get_by_role("button", name="Try again").click()
        expect(page.get_by_role("heading", name="Today", exact=True)).to_be_visible()
        browser.close()


def test_online_connection_error_opens_fresh_sign_in(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        sign_in(page, app_url)
        page.wait_for_function("navigator.serviceWorker.controller !== null")
        page.get_by_role("link", name="Plants", exact=True).click()

        session_check = f"{app_url}/api/me"
        login_check = f"{app_url}/api/status"
        page.route(session_check, lambda route: route.abort())
        page.route(login_check, lambda route: route.abort())
        destination = "#/plants"
        with page.expect_response(f"{app_url}/login", timeout=5000) as navigation:
            page.reload(wait_until="commit")
        response = navigation.value
        assert response.ok and response.request.is_navigation_request() and not response.from_service_worker
        expect(page).to_have_url(f"{app_url}/login{destination}")
        expect(page.get_by_role("heading", name="Can't reach Plants")).to_be_visible()
        expect(page.get_by_role("link", name="Open sign-in")).to_have_count(0)

        page.unroute(login_check)
        page.get_by_role("button", name="Try again").click()
        expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()

        page.unroute(session_check)
        page.get_by_label("Username").fill("admin-test")
        page.get_by_label("Password").fill("password-123")
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page).to_have_url(f"{app_url}/{destination}")
        expect(page.get_by_role("heading", name="Plants", exact=True)).to_be_visible()
        browser.close()


def test_rejected_photo_retry_uses_saved_plant(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        sign_in(page, app_url)
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        page.locator("#lib option").nth(1).wait_for(state="attached")
        page.fill("#f-name", "Retry fern")
        page.set_input_files("#f-photo", {"name": "bad.png", "mimeType": "image/png", "buffer": b"invalid"})
        page.click("#plant-form button.primary")
        expect(page.locator("#toast")).to_contain_text("Plant added. Photo upload failed")
        expect(page.get_by_role("heading", name="Retry fern")).to_be_visible()
        page.click("#add-photo")
        page.set_input_files("#ph-file", {
            "name": "fern.png", "mimeType": "image/png", "buffer": page.screenshot(),
        })
        page.click("#photo-form button.primary")
        expect(page.locator(".tl-photo")).to_have_count(1)
        plants = page.request.get(f"{app_url}/api/plants").json()
        matches = [plant for plant in plants if plant["name"] == "Retry fern"]
        assert len(matches) == 1 and matches[0]["photo"]
        browser.close()
