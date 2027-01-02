"""Sub-pages without the clutter (IV-11AL): a figure that cannot be known is never a 0, a result that is missing says
what to add, and what is read once in a while waits behind one tap."""
import re
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest

from lightning.database.currencies import CurrencyRegistry
from lightning.ui.phone.router import mount_phone
from lightning.ui.status import result_gap
from lightning.ui.web import create_app
from tests.test_phone_sheets_browser import phone_page, playwright_chromium  # noqa: F401  (fixtures: a real phone page)


@pytest.fixture
def dollars(c):
    """Its last rate is too old to value it with."""
    CurrencyRegistry(c.db).register("USD")
    c.fx.save("USD", "2026-01-01", "50")
    return c.account_flows.open_account("Dollar savings", "BANK", "2026-01-01", "1000", currency="USD")


@pytest.fixture
def phone(c):
    app = create_app(c)

    @app.middleware("http")
    async def as_a_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    mount_phone(app)
    with TestClient(app) as client:
        yield client


def test_cash_with_no_rate_is_told_apart_from_an_empty_account(c, dollars):
    usd, cib = dollars, c.account_flows.open_account("CIB", "BANK", "2026-01-01", "0")
    assert c.reporting.cash_when_unvalued(usd.id, "2026-01-02") is None  # the rate values it
    assert c.reporting.cash_when_unvalued(usd.id, "2026-12-01") == Decimal("1000")
    assert c.reporting.cash_when_unvalued(cib.id, "2026-12-01") is None


def test_a_dollar_account_with_no_rate_shows_its_dollars(phone, dollars):
    """It read 0 on Accounts, and 0 USD at the top of its own page."""
    row = phone.get("/money/accounts").text.split(f'href="/accounts/{dollars.id}"')[1].split("</a>")[0]
    assert "1,000" in row and "USD" in row
    page = phone.get(f"/accounts/{dollars.id}").text
    assert "No dollar rate yet, so its EGP value is unknown" in page
    assert "1,000" in page.split('class="phone-hero', 1)[1].split("</section>")[0]


def test_the_gap_names_the_one_thing_to_add():
    dollar = {"reason": "No USD/EGP rate on or before 2026-12-22"}
    price = {"reason": "No price on or before 2026-12-22"}
    assert result_gap([], "month", True) is None
    assert result_gap([dollar], "month", True)["action"] == "Add the dollar rate"
    assert result_gap([dollar], "month", True)["text"].endswith("this month’s result")
    assert result_gap([dollar], "ytd", True)["text"] == "to see the result"
    assert result_gap([dollar, price], "month", True)["action"] == "Add the missing prices"
    euro = {"reason": "No EUR/EGP rate on or before 2026-12-22"}
    assert result_gap([euro], "month", True)["values"] == {"currency": "EUR"}
    assert result_gap([dollar, euro], "month", True)["action"] == "Add the missing rates"


def test_the_new_buttons_are_whole_in_arabic():
    """The general "Add ..." rule turned them into half a sentence."""
    from lightning.ui.i18n import translate
    for text in ("Add a trade", "Add the dollar rate", "Add the missing rates", "Add the missing prices"):
        assert not re.search("[A-Za-z]", translate(text, "ar")), text


def test_value_updates_are_grouped_by_day_and_zeros_are_left_out(c):
    account = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-09-01", "10000")
    moved = c.assets.create_investment("Moved fund", "FUND.EQUITY", "F1")
    still = c.assets.create_investment("Still fund", "FUND.EQUITY", "F2")
    c.investments.add_holding(account.id, moved.id, "10", "1000", "2026-09-01")
    c.investments.add_holding(account.id, still.id, "20", "1000", "2026-09-01")
    c.assets.set_price(moved.id, "2026-09-30", "110")
    c.assets.set_price(still.id, "2026-09-30", "50")
    assert c.reevaluations.process_date("2026-09-30", "MONTH_END")
    day, = c.reevaluations.moved_by_day()
    assert (day["date"], day["total"], len(day["rows"])) == ("2026-09-30", Decimal("100"), 1)


def _account(page, origin, name):
    page.goto(origin + "/money/accounts")
    page.get_by_text(name, exact=True).first.click()
    page.wait_for_selector(".phone-more-menu")


@pytest.mark.parametrize("name", ["CIB Payroll", "THNDR"])
def test_the_more_menu_opens_inside_the_screen(phone_page, name):  # noqa: F811
    page, origin = phone_page
    _account(page, origin, name)
    page.click(".phone-more-menu > summary")
    box = page.locator(".phone-more-menu > div").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 390
    assert page.locator(".phone-more-menu").get_by_text("Edit account", exact=True).is_visible()   # its last row, with no scrolling
    page.goto(page.url.split("?")[0] + "?preset=all_time")
    page.get_by_role("link", name="Views", exact=True).click()
    assert page.locator("#phone-views > .phone-period-panel").is_visible()


def test_add_a_trade_opens_the_buy_and_sell_form_on_what_the_broker_holds(phone_page):  # noqa: F811
    page, origin = phone_page
    _account(page, origin, "THNDR")
    page.goto(page.url.split("?")[0] + "?preset=all_time")   # the broker's page opens on what it holds
    page.get_by_role("link", name="Add a trade").click()
    form = page.locator('[data-add-sheet="invest"]')
    form.locator("[data-holding]", has_text="COMI").click()
    for kind in ("Buy more", "Sell", "Dividend", "New price", "Split or bonus shares", "Lost all its value"):
        assert form.locator("[data-pane='act']").get_by_text(kind, exact=True).is_visible()
    form.locator("[data-pane='act']").get_by_text("Sell", exact=True).click()   # units first: All fills them in, and the money with them
    form.get_by_role("button", name="All", exact=True).click()
    form.locator("[data-value='each']", has_text="at today").wait_for()
    form.locator("[data-value='left']", has_text="0 left").wait_for()
    assert form.locator("[name='amount']").input_value() == "150" and form.locator("[name='total']").input_value().replace(",", "").isdigit()
