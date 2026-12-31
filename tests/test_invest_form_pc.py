"""The buy and sell form on the PC (Mohamed, 2026-12-31): the same form as the phone's, what you own beside what happened to it."""
from decimal import Decimal as D

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright

from lightning.core.dates import fmt_date, today
from lightning.runtime.http import Host
from lightning.ui.pc import mount_pc
from lightning.ui.web import create_app
from tests.browser_support import require_chromium
from tests.test_update_value import held  # noqa: F401


@pytest.fixture
def desk(held):  # noqa: F811
    c = held
    app = create_app(c)
    mount_pc(app)
    host = Host(lambda _: app).start()
    try:
        with sync_playwright() as p, p.chromium.launch(executable_path=require_chromium()) as browser:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.set_default_timeout(8000)
            yield c, page, host.origin
    finally:
        host.stop()


def _sheet(page):
    page.locator("#app-popup .add-sheet.is-live").wait_for()
    return page.locator("#app-popup .add-sheet")


def test_a_sale_for_someone_else_is_made_from_the_brokers_page(desk):
    c, page, origin = desk
    page.goto(f"{origin}/accounts/{c.broker}?preset=all_time")
    page.get_by_role("link", name="Add a trade").click()
    sheet = _sheet(page)
    sheet.locator("[data-holding]", has_text="COMI").click()
    assert sheet.locator("[data-holding]", has_text="COMI").get_attribute("aria-pressed") == "true"
    sheet.locator(".add-big").get_by_text("Sell", exact=True).click()
    assert sheet.locator("[data-own-list]").is_visible() and not sheet.locator("[data-keypad]").is_visible()   # both sides at once, no keys
    sheet.locator("[data-people] button", has_text="Nadia").click()
    sheet.get_by_role("button", name="Half", exact=True).click()
    sheet.locator("[data-value='left']", has_text="100 left").wait_for()
    save = sheet.locator(".phone-save")
    assert save.inner_text() == "Sell 100 COMI"
    box, frame = save.bounding_box(), page.locator("#app-popup").bounding_box()
    assert box["y"] + box["height"] <= frame["y"] + frame["height"] <= 800
    save.click()
    page.locator("#app-popup").wait_for(state="hidden")
    page.wait_for_load_state()
    now = fmt_date(today())
    assert (c.investments.holding_for_owner(c.broker, c.comi, now, c.nadia), c.investments.holding_for_owner(c.broker, c.comi, now, None)) == (D(100), D(120))


def test_the_rare_ones_wait_behind_more_and_add_reaches_the_form(desk):
    _, page, origin = desk
    page.goto(origin + "/investments")
    page.locator(".side-add").click()
    page.locator("#app-popup").get_by_role("link", name="Invest", exact=True).click()
    sheet = _sheet(page)
    sheet.locator("[data-holding]", has_text="COMI").click()
    chips = sheet.locator(".add-big")
    assert not chips.get_by_text("Lost all its value", exact=True).is_visible()
    chips.get_by_text("More", exact=True).click()
    chips.get_by_text("Lost all its value", exact=True).click()
    assert chips.locator("[aria-pressed='true']").inner_text() == "Lost all its value" and not chips.get_by_text("Capital paid back").is_visible()
    tiles, figure = sheet.locator(".add-tiles").bounding_box(), chips.bounding_box()
    assert tiles["y"] >= figure["y"] + figure["height"]
