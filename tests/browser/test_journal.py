import re

from playwright.sync_api import expect, sync_playwright

from .helpers import PORT, sign_in, start_server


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
