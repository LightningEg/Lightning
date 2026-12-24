"""BT-12BE: Save on Add gold asks "Is this the same payment?" when the bank's message already recorded it."""
from types import SimpleNamespace

import pytest

from lightning.demo import build_demo
from lightning.runtime.app import SessionGate
from lightning.runtime.http import Guard, Host
from lightning.runtime.roles import SessionRole
from lightning.ui.i18n import translate
from lightning.ui.web import create_app
from tests.browser_support import require_chromium


@pytest.fixture
def gold_page(c, monkeypatch):
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright
    chromium = require_chromium()
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-24")
    build_demo(c)
    session = SimpleNamespace(container=c, paths=None, journal=None, borrowed=None, role=SessionRole.HOME,
                              token="test-gold-session", csrf="test-gold-csrf")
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


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_save_asks_escape_goes_back_and_yes_leaves_one_payment(gold_page, c, locale):
    from playwright.sync_api import expect
    page, host = gold_page
    c.settings.set("locale", locale)
    bank = next(a.id for a in c.accounts.list() if a.name == "CIB Payroll")
    paid = c.transactions.record_outflow("2026-12-24", bank, "20,000", c.categories.get_by_code("EXP.PERSONAL.SHOPPING").id,
                                         counterparty="BTC Gold")
    left = c.reporting.account_balance(bank)
    page.goto(host.origin + "/investments/gold/new")
    page.locator('[name="name"]').fill("5g bar")
    page.locator('[name="weight"]').fill("5")
    page.locator('[name="total"]').fill("20,000")
    page.locator('select[name="paid_from"]').evaluate("(field, id) => { field.value = id; field.dispatchEvent(new Event('change', {bubbles: true})); }", str(bank))
    save = page.locator("form[data-same-payment] button.primary")
    save.click()
    dialog = page.locator("dialog.ask-dialog[open]")
    expect(dialog.get_by_role("heading")).to_have_text(translate("Is this the same payment?", locale))
    expect(dialog).to_contain_text("BTC Gold")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert page.url.endswith("/investments/gold/new") and not c.transactions.get(paid.id).is_void
    save.click()
    dialog.get_by_role("button", name=translate("Yes, the same", locale), exact=True).click()
    page.wait_for_url("**/investments?**")
    assert c.transactions.get(paid.id).is_void and c.reporting.account_balance(bank) == left
