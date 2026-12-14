
from playwright.sync_api import expect, sync_playwright

from .helpers import sign_in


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
