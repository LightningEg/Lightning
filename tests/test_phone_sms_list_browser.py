"""From SMS's one list in a real browser (owner, 2026-12-22): the sheets walk the list without leaving the page."""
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
    more = sheet.locator(".sms-more")
    assert not more.is_visible()
    sheet.locator(".sms-chips label", has_text="More").tap()
    assert more.is_visible()                                       # More opens the whole list of categories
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
    page.locator("a[href='#sms-paste']").tap()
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
