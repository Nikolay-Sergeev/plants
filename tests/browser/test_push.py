import json

import pytest
from playwright.sync_api import expect, sync_playwright

from .helpers import PORT, sign_in, start_server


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
