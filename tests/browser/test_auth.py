
import pytest
from playwright.sync_api import expect, sync_playwright

from .helpers import sign_in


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
