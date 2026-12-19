import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import expect, sync_playwright

from .helpers import sign_in


def test_move_plant_to_graveyard_and_restore(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        sign_in(page, app_url)
        name = "Memorial fern"
        plant = page.request.post(f"{app_url}/api/plants", data={"name": name})
        assert plant.ok
        page.get_by_role("link", name="Plants", exact=True).click()
        graveyard = page.get_by_role("link", name="Graveyard", exact=True)
        expect(graveyard).to_have_count(1)
        expect(page.locator("#plant-grid + footer")).to_contain_text("Graveyard")
        graveyard.click()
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
        expect(row).to_be_visible()
        upcoming = page.get_by_text("Next 7 days", exact=True)
        upcoming.click()
        expect(row).to_be_hidden()
        upcoming.click()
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


def test_library_outage_and_failed_save_preserve_input(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        sign_in(page, app_url)
        page.route("**/api/library", lambda route: route.fulfill(status=503, json={"detail": "Unavailable"}))
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        expect(page.get_by_text("Starter library unavailable.", exact=False)).to_be_visible()
        page.fill("#f-name", "Retry orchid")
        page.fill("#f-notes", "Keep this note")
        page.route("**/api/plants", lambda route: route.abort(), times=1)
        page.click("#plant-form button.primary")
        expect(page.locator("#form-error")).to_contain_text("Connection lost")
        expect(page.locator("#f-notes")).to_have_value("Keep this note")
        assert "notes=" not in page.url
        page.click("#plant-form button.primary")
        expect(page.get_by_role("heading", name="Retry orchid", exact=True)).to_be_visible()
        browser.close()


def test_save_timeout_keeps_draft_and_does_not_retry(app_url):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        sign_in(page, app_url)
        page.get_by_role("link", name="Plants", exact=True).click()
        page.get_by_role("button", name="Add plant").click()
        page.fill("#f-name", "Unconfirmed save")
        page.evaluate("""() => {
          const fetch = window.fetch;
          window.attempts = 0;
          window.fetch = (url, opts) => {
            if (url !== '/api/plants' || opts.method !== 'POST') return fetch(url, opts);
            window.attempts++;
            return new Promise((_, reject) => opts.signal.addEventListener('abort', () => reject(opts.signal.reason)));
          };
          const later = window.setTimeout;
          window.setTimeout = (fn, delay, ...args) => later(fn, delay === 20000 ? 25 : delay, ...args);
        }""")
        page.click("#plant-form button.primary")
        expect(page.locator("#form-error")).to_contain_text("Request timed out")
        expect(page.locator("#f-name")).to_have_value("Unconfirmed save")
        expect(page.locator("#plant-form button.primary")).to_be_enabled()
        assert page.evaluate("window.attempts") == 1
        browser.close()
