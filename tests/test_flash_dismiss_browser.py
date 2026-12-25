"""Owner, 2026-11-14: a save message leaves by itself after 5 seconds, Undo or not, and its X closes it at once."""
from types import SimpleNamespace

import pytest

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def page_and_host(c):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-flash-session", csrf="test-flash-csrf")
    app = create_app(c)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    host = Host(lambda cfg: Guard(SessionGate(app, session), cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.goto(host.launch_url)
                yield page, host
    finally:
        host.stop()


def test_a_save_message_with_undo_leaves_after_five_seconds_and_x_closes_it(page_and_host):
    from playwright.sync_api import expect
    page, host = page_and_host
    page.goto(host.origin + "/categories")
    button = page.locator("button[data-confirm-delete]").first
    button.click()
    page.locator('dialog.ask-dialog[open] [data-ask="yes"]').click()
    flash = page.locator("main > .flash:not(.error):not(.device-line)")
    expect(flash).to_have_count(1)
    expect(flash.locator(".flash-close")).to_be_visible()
    page.mouse.move(0, 799)  # not resting on the message
    expect(flash).to_have_count(0, timeout=8000)

    page.goto(host.origin + "/categories?msg=Saved.")
    flash = page.locator("main > .flash:not(.error):not(.device-line)")
    expect(flash).to_have_count(1)
    flash.locator(".flash-close").click()
    expect(flash).to_have_count(0, timeout=1000)


@pytest.fixture
def phone_page(c):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    from lightning.ui.phone.router import mount_phone
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-flash-phone", csrf="test-flash-phone-csrf")
    app = create_app(c)
    mount_phone(app)

    @app.get("/profiles/health")
    async def health():
        return {"locked": False, "session": session.token}

    gate = SessionGate(app, session)
    gate.phone = True
    host = Host(lambda cfg: Guard(gate, cfg)).start()
    try:
        with sync_playwright() as p:
            with p.chromium.launch(executable_path=chromium, args=["--no-sandbox"]) as browser:
                page = browser.new_page(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True)
                page.goto(host.launch_url)
                yield page, host
    finally:
        host.stop()


def test_the_phone_message_leaves_too_and_its_x_is_a_full_size_target(phone_page):
    from playwright.sync_api import expect
    page, host = phone_page
    page.goto(host.origin + "/home?msg=Saved.")
    flash = page.locator(".phone-flash")
    expect(flash).to_be_visible()
    close = flash.locator(".flash-close")
    box = close.bounding_box()
    assert box["width"] >= 44 and box["height"] >= 44
    expect(flash).to_be_hidden(timeout=8000)

    page.goto(host.origin + "/home?msg=Saved.")
    expect(page.locator(".phone-flash")).to_be_visible()
    page.locator(".phone-flash .flash-close").tap()
    expect(page.locator(".phone-flash")).to_be_hidden(timeout=1000)


def test_the_working_message_never_covers_the_tabs_and_has_an_x(phone_page):
    """Owner, 2026-12-26: "Working…" lay over the Money tab; every message has an X."""
    from playwright.sync_api import expect
    page, host = phone_page
    page.route("**/slow-answer", lambda route: None)  # never answered: the work goes on
    page.goto(host.origin + "/home")
    page.evaluate("() => { fetch('/slow-answer').catch(() => {}); }")
    note = page.locator("#busy-toast")
    expect(note).to_be_hidden()
    expect(note).to_be_visible(timeout=3000)
    page.wait_for_timeout(400)  # its short way up
    assert page.evaluate("""() => { const foot = document.querySelector('#busy-toast').getBoundingClientRect().bottom;
      return [...document.querySelectorAll('.phone-tab, .phone-add-disc')].every(e => foot <= e.getBoundingClientRect().top); }""")
    assert note.locator(".say-mark.is-working").count() == 1
    close = note.locator(".flash-close").bounding_box()
    assert close["width"] >= 44 and close["height"] >= 44
    note.locator(".flash-close").tap()
    expect(note).to_be_hidden(timeout=1000)


def test_a_problem_stays_until_its_x(phone_page):
    from playwright.sync_api import expect
    page, host = phone_page
    page.goto(host.origin + "/accounts/new")
    page.evaluate("() => HTMLFormElement.prototype.submit.call([...document.querySelectorAll('main form[method=post]')].pop())")
    problem = page.locator(".flash.error.is-page")
    page.wait_for_timeout(6000)  # longer than a success stays
    expect(problem).to_be_visible()
    assert problem.locator(".say-mark.is-wrong").count() == 1
    problem.locator(".flash-close").tap()
    expect(problem).to_have_count(0)


def test_a_message_inside_a_popup_never_freezes_the_page(phone_page):
    """The pop-up is watched for changes, so a mark drawn again on every look went round for ever."""
    page, host = phone_page
    page.goto(host.origin + "/home")
    marks = page.evaluate("""async () => {
      const box = document.getElementById('app-popup-content'), real = Element.prototype.prepend;
      let drawn = 0;
      Element.prototype.prepend = function (...nodes) { if (++drawn < 20) real.apply(this, nodes); };
      box.innerHTML = '<div class="flash">Saved.</div>';
      await new Promise(done => setTimeout(done, 300));
      return [drawn, box.querySelectorAll('.say-mark').length]; }""")
    assert marks == [1, 1]
