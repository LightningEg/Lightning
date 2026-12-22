"""No card on the phone lets its words or buttons touch its edge (IV-11AM4, the owner's photo of From SMS, 2026-12-22):
every main page with the sample household, measured in a browser. The measure is tools/phone_check.py's CRAMPED."""
from types import SimpleNamespace

import pytest

from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app
from tests.browser_support import require_chromium
from tools.phone_check import CRAMPED, PAGES

# Pages of the profile picker need the desktop shell, not a plain profile.
OWN_SHELL = ("/profiles", "/profiles/devices", "/pc?for=/checks", "/settings/licences")
MORE = ("/deposits/{DEPOSIT}", "/gameya/{GAMEYA}", "/investments/gold/new", "/reimbursements", "/payday",
        "/accounts/{BANK}/ownership/new", "/settings/ask-ai", "/settings?section=currencies&tab=rates",
        "/plan/scenarios?what=income", "/plan/scenarios?what=bill")


@pytest.fixture
def phone(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-22")
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    load_mohab_2026(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-phone-room-session", csrf="test-phone-room-csrf")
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
                page = browser.new_page(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
                page.goto(host.launch_url)
                yield SimpleNamespace(page=page, origin=host.origin)
    finally:
        host.stop()


def test_every_card_keeps_its_words_off_its_edge(phone, c):
    ids = {}
    for account in c.accounts.list():
        ids.setdefault(account.account_type.value, account.id)
    paths = [path for path in PAGES if path not in OWN_SHELL]
    paths += [path.split("{")[0] + str(ids[path.split("{")[1].split("}")[0]]) + path.split("}")[1] if "{" in path else path for path in MORE]
    cramped, drawn = {}, 0
    for path in paths:
        response = phone.page.goto(phone.origin + path)
        if response.status == 404:  # an id only the crawl's own profile has
            continue
        assert response.status == 200, (path, response.status)
        drawn += 1
        if found := phone.page.evaluate(CRAMPED):
            cramped[path] = found
    assert drawn > len(paths) * 0.9, f"only {drawn} of {len(paths)} pages opened"
    assert not cramped, cramped


def test_the_measure_sees_a_card_with_no_padding(phone):
    """The card in the owner's photo, and the same card with room."""
    card = '<section class="phone-section" style="background:#fff;padding:{}"><button class="btn">Paste a message</button></section>'
    phone.page.set_content(card.format("0"))
    assert any("Paste a message" in found for found in phone.page.evaluate(CRAMPED))
    phone.page.set_content(card.format("16px"))
    assert phone.page.evaluate(CRAMPED) == []
