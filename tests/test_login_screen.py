"""The login screen (owner's pick, 2026-12-25): the sky says the same time of day as the greeting and Home, the phone asks
for the fingerprint once by itself, and the form stays in reach with the keyboard open, in English and Arabic."""
import datetime as dt
import re
import time

import pytest

from browser_support import fill_new_profile, require_chromium
from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Host
from lightning.security.biometric import FingerprintUnlock, Outcome
from lightning.ui.phone.screens.home import greeting_at
from test_biometric_unlock import FakeBridge, db_of, lock, phone, turn_on  # noqa: F401  (phone is a fixture)
from test_profile_app import PASSWORD, token

ASKS = re.compile(r'action="/profiles/unlock/fingerprint"[^>]* data-ask')


def refuse(browser, db):
    return browser.post("/profiles/unlock/fingerprint",
                        data={"csrf": token(browser.get("/profiles").text), "db": db, "from": "start"})


@pytest.mark.parametrize("hour, says, evening", [(3, "Good evening", True), (9, "Good morning", False),
                                                 (16, "Good afternoon", False), (17, "Good evening", True)])
def test_the_sky_agrees_with_the_greeting_on_login_and_home(phone, monkeypatch, hour, says, evening):  # noqa: F811
    browser, app, *_ = phone
    monkeypatch.setattr("lightning.core.dates.now", lambda: dt.datetime(2026, 10, 4, hour))
    home = browser.get("/").text
    lock(browser)
    login = browser.get("/profiles").text
    assert says in login and greeting_at(hour) == says      # Home's own words, once its first steps are done
    for page in (home, login):
        assert bool(re.search(r'<body[^>]* class="[^"]*\bis-evening\b', page)) is evening


def test_the_fingerprint_is_asked_for_once_as_the_app_opens_and_never_after_lock_or_cancel(phone):  # noqa: F811
    browser, app, bridge, *_ = phone
    db = db_of(app)
    turn_on(browser)
    lock(browser)
    assert not ASKS.search(browser.get("/profiles").text)          # locked by hand: it waits for its button
    app.session.ask_fingerprint = True                             # as after opening the app, or an idle lock
    assert ASKS.search(browser.get("/profiles").text)
    assert not ASKS.search(browser.get("/profiles").text)
    bridge.script = [Outcome.CANCELLED]
    page = refuse(browser, db)
    assert 'aria-label="Use fingerprint"' in page.text and 'name="password"' in page.text and not ASKS.search(page.text)


def test_an_idle_lock_asks_for_the_fingerprint_again(phone):  # noqa: F811
    browser, app, *_ = phone
    turn_on(browser)
    app.session.ask_fingerprint = False
    app.session.idle_seconds = 0
    until = time.monotonic() + 10
    while app.session.container is not None and time.monotonic() < until:
        time.sleep(.1)
    assert app.session.container is None and ASKS.search(browser.get("/profiles").text)


def test_password_open_and_fingerprint_stay_in_view_with_the_keyboard_open(tmp_path):
    chromium = require_chromium()
    from playwright.sync_api import sync_playwright
    unlock = FingerprintUnlock(tmp_path / "app" / "biometric", FakeBridge())
    host = Host(lambda c: profile_app(c, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True,
                                      biometric=unlock)).start()
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True)
            page.goto(host.launch_url)
            page.goto(host.origin + "/profiles/new")
            fill_new_profile(page, "Mohab", PASSWORD)
            send = """async ([to, more]) => { const csrf = document.querySelector('input[name=csrf]').value;
                      await fetch(to, {method:'POST', body:new URLSearchParams({csrf, ...more})}) }"""
            page.goto(host.origin + "/profiles/fingerprint")
            page.evaluate(send, ["/profiles/fingerprint", {"action": "on", "password": PASSWORD}])
            page.goto(host.origin + "/profiles")
            page.evaluate(send, ["/profiles/lock", {}])
            for language in ("en", "ar"):
                page.set_viewport_size({"width": 360, "height": 740})
                page.goto(host.origin + "/profiles")
                if language == "ar":
                    page.click(".gate-language button")
                    page.wait_for_selector("html[dir=rtl]")
                page.fill(".start-field input", "not the password")
                page.click(".start-open .button-primary")
                page.wait_for_selector(".start-error")              # the message takes a line of its own
                page.set_viewport_size({"width": 320, "height": 300})
                page.evaluate("scrollTo(0, 0)")
                for control in (".start-field input", ".start-open .button-primary", ".start-finger"):
                    page.wait_for_function("s => document.querySelector(s).getBoundingClientRect().bottom <= 300", arg=control)
                    box = page.locator(control).bounding_box()
                    assert box["y"] >= 0 and box["y"] + box["height"] <= 300, (language, control, box)
                    assert box["x"] >= 0 and box["x"] + box["width"] <= 320, (language, control, box)
                assert page.evaluate("document.documentElement.scrollWidth") <= 320
                # Nothing of the scene lies over the form.
                assert page.evaluate("""() => { const b = document.querySelector('.start-open .button-primary').getBoundingClientRect();
                    return document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2).closest('button') !== null }""")
    finally:
        host.stop()


def test_the_boat_sails_at_the_top_corner_from_the_press_until_the_answer(tmp_path):
    chromium = require_chromium()
    from playwright.sync_api import sync_playwright
    host = Host(lambda c: profile_app(c, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True)).start()
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
            page = browser.new_page(viewport={"width": 320, "height": 640}, is_mobile=True, has_touch=True)
            page.goto(host.launch_url)
            page.goto(host.origin + "/profiles/new")
            fill_new_profile(page, "Mohab", PASSWORD)
            page.goto(host.origin + "/profiles")
            page.evaluate("""async () => { const csrf = document.querySelector('input[name=csrf]').value;
                              await fetch('/profiles/lock', {method:'POST', body:new URLSearchParams({csrf})}) }""")
            # Pressed and read in one breath: the sign is there at once, before any answer can be.
            press = """word => { document.querySelector('.start-field input').value = word;
                       document.querySelector('.start-open .button-primary').click();
                       const sign = document.querySelector('.gate-working'), box = sign.getBoundingClientRect();
                       return {boat: !!sign.querySelector('.say-boat'), says: sign.textContent, seen: sign.querySelector('.start-sr').offsetWidth, left: box.left, right: box.right, top: box.top,
                               wide: document.documentElement.scrollWidth, language: document.querySelector('.gate-language').offsetWidth} }"""
            for language, word in (("en", "Opening…"), ("ar", "بيفتح…")):
                page.goto(host.origin + "/profiles")
                if language == "ar":
                    page.click(".gate-language button")
                    page.wait_for_selector("html[dir=rtl]")
                assert not page.is_visible(".gate-working")
                sign = page.evaluate(press, "not the password")
                assert sign["boat"] and sign["says"] == word and sign["seen"] <= 1 and 0 <= sign["top"] < 60, sign
                assert 300 < sign["right"] <= 320 if language == "en" else 0 <= sign["left"] < 20, sign
                assert sign["language"] == 0 and sign["wide"] <= 320, sign
                page.wait_for_selector(".start-error")   # refused: the page is itself again
                assert not page.is_visible(".gate-working") and page.is_visible(".gate-language")
            page.evaluate(press, PASSWORD)
            page.wait_for_url(host.origin + "/start/account")
    finally:
        host.stop()
