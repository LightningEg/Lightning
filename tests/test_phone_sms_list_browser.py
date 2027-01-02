"""From SMS's one list in a real browser (owner, 2026-12-22): the sheets walk the list without leaving the page."""
import contextlib
from datetime import datetime

import pytest

from tests.test_phone_add_browser import phone  # noqa: F401
from tests.test_sms_autosave import NBE_UBER


def _seed(c):
    sender, text, when = NBE_UBER
    c.settings.set("sms_save_mode", "review")
    c.sms_imports.assign("2093", c.sms_imports.choices()[0].id)
    c.sms_imports.read([(sender, text.replace("Uber", shop).replace("147.87", amount), when)
                        for shop, amount in (("IKEA CFC", "1250.00"), ("CILANTRO", "85.00"))])
    c.sms_imports.read([(sender, text.replace("Uber", "SHELL MAADI").replace("2093", "9876").replace("147.87", "300.00"), when)])


def test_save_next_walks_the_list_inside_the_sheet(phone, c):  # noqa: F811
    page, host = phone
    _seed(c)
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    page.goto(host.origin + "/sms")
    page.locator(".sms-list a").first.tap()
    sheet = page.locator("#app-popup .sms-sheet")
    sheet.wait_for()
    tiles = sheet.locator("label.sms-tile:visible")
    assert tiles.count() == 5                                      # five, then Other opens the rest, as in Add
    assert page.evaluate("document.activeElement.hasAttribute('data-popup-title')")   # no keyboard until the search is tapped
    find = sheet.locator("[data-sms-find]")
    find.fill("educ")
    tiles.filter(has_text="Education").wait_for()
    find.fill("")
    page.wait_for_function("() => document.querySelectorAll('label.sms-tile:not([hidden])').length === 5")
    sheet.locator("[data-sms-other]").tap()
    assert tiles.count() > 5
    for shop in ("IKEA CFC", "CILANTRO", "SHELL MAADI"):
        page.locator("#app-popup .sms-sheet .phone-note", has_text=shop).first.wait_for()
        if shop == "SHELL MAADI":
            sheet.locator("input[name=account]").first.locator("..").tap()
        sheet.locator("input[name=category]").first.locator("..").tap()
        sheet.locator("button.primary").tap()
    page.locator("#app-popup [data-popup-title]", has_text="All checked").wait_for()
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before + 3
    page.locator("#app-popup a[data-popup-close]").tap()
    page.wait_for_url("**/sms")
    page.locator(".sms-list-head h2", has_text="Nothing to check").wait_for()   # the page behind is current again


def test_the_menu_opens_paste_and_an_address_opens_what_saved_itself(phone, c):  # noqa: F811
    page, host = phone
    _seed(c)
    page.goto(host.origin + "/sms")
    assert not page.locator("#sms-messages").is_visible()
    page.locator(".sms-list-head summary").tap()
    page.locator(".sms-list-head a[href='#sms-paste']").tap()
    page.locator("#sms-messages").wait_for(state="visible")
    page.goto(host.origin + "/sms?again=1")                          # and from Something missing? (NF-12AU)
    page.locator("#sms-missing > summary").tap()
    page.locator("#sms-missing a[href='#sms-paste']").tap()
    page.locator("#sms-messages").wait_for(state="visible")
    c.counterparties.create("Kiosk Nour", next(cat.id for cat in c.categories.pickable() if cat.movement.value == "OUTFLOW"))
    c.settings.set("sms_save_mode", "classified")
    sender, text, when = NBE_UBER
    assert c.sms_imports.read([(sender, text.replace("Uber", "Kiosk Nour"), when)])["saved"] == 1
    page.goto(host.origin + "/home")
    page.goto(host.origin + "/sms#saved")
    page.locator("#saved .phone-sheet-panel form[action='/sms/undo'] button").first.wait_for(state="visible")
    width = page.evaluate("() => [document.documentElement.scrollWidth, innerWidth]")
    assert width[0] <= width[1]                                      # nothing runs off a 320 px phone


@pytest.mark.parametrize("locale", ["en", "ar"])
def test_a_first_week_never_meets_a_sheet_with_no_way_forward(tmp_path, monkeypatch, locale):
    """Owner, 2026-12-22: with no account yet, Add and a bank message lead to one; a withdrawal leads to a cash account."""
    from lightning.bootstrap import build
    from tests import test_phone_add_browser as host_of
    from tests.test_phone_sms_list import WITHDRAWAL
    monkeypatch.setattr(host_of, "load_mohab_2026", lambda c: None)
    c = build(tmp_path / "first.db")
    c.settings.set("locale", locale)
    c.sms_imports.read([("CIB", WITHDRAWAL, datetime(2026, 10, 4, 19, 29))])
    session = contextlib.contextmanager(host_of.phone.__wrapped__)(c) if hasattr(host_of.phone, "__wrapped__") else \
        contextlib.contextmanager(host_of.phone._get_wrapped_function())(c)
    with session as (page, host):
        page.set_default_timeout(20000)
        page.goto(host.origin + "/home")
        page.locator("a.phone-add").tap()
        page.locator("a[href='/accounts/new?return_to=/accounts/add-transaction']").wait_for()
        page.goto(host.origin + "/sms")
        page.locator(".sms-list a").first.tap()
        page.locator("#app-popup .sms-sheet a.phone-save").tap()
        page.locator("#app-popup input[name=name]").fill("CIB Current")
        page.locator("#app-popup input[name=opening_balance]").fill("15000")
        page.locator("#app-popup button.phone-save, #app-popup button.primary").last.tap()
        page.locator(".phone-flash:visible").wait_for()                       # back where the message waits, drawn again
        page.locator(".sms-list a").first.tap()
        page.locator("#app-popup .sms-sheet button.primary").tap()            # its card's account, the only one
        page.locator("#app-popup .sms-sheet a.phone-save[href*='type=CASH']").tap()
        assert page.locator("#app-popup select[name=account_type]").input_value() == "CASH"
        page.locator("#app-popup input[name=name]").fill("Cash")
        page.evaluate("document.querySelector('.phone-flash').hidden = true")   # the first save's word
        page.locator("#app-popup button.phone-save, #app-popup button.primary").last.tap()
        page.locator(".phone-flash:visible").wait_for()                       # already on /sms, so wait for the new word
        page.locator(".sms-list a").first.tap()
        page.locator("#app-popup .sms-sheet button.primary").tap()
        page.locator("#app-popup a[data-popup-close]").wait_for()
    moved = c.db.one("SELECT date FROM transactions WHERE type='TRF'")
    assert moved["date"] == "2026-10-04"
    named = {account.name: c.reporting.account_value(account.id, "2026-12-31") for account in c.accounts.list()}
    assert named == {"CIB Current": 15000, "Cash": 5000}                      # the typed balance is still today's
    c.db.close()
