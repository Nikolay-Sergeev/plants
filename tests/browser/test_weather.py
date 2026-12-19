import json

import pytest
from playwright.sync_api import expect, sync_playwright

from .helpers import sign_in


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
        expect(weather.get_by_role("heading", name="5-day forecast")).to_be_visible()
        weather.locator("summary").click()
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
