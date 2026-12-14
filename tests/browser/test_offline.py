
from playwright.sync_api import expect, sync_playwright

from .helpers import sign_in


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
