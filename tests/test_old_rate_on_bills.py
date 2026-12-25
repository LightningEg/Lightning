"""A bill in another currency is worked out at the last known rate, and a "!" beside it says which (owner, 2026-12-25)."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import fmt_date, today
from lightning.fx import save_rate
from lightning.ui.pc import mount_pc
from lightning.ui.web import create_app
from test_phone_capture import _phone

MARK = "Worked out at the rate of"


@pytest.fixture
def bill(c):
    c.currencies.register("USD")
    dollars = c.account_flows.open_account("Dollars", "BANK", fmt_date(today() - timedelta(days=100)), "0", currency="USD",
                                           institution="CIB")
    food = c.categories.get_by_code("EXP.PERSONAL.FOOD").id
    c.planning.create(kind="BILL", name="Netflix", amount="10", frequency="MONTHLY",
                      start_date=fmt_date(today() + timedelta(days=2)), account_id=dollars.id, category_id=food)
    return c


def rate(c, days):
    save_rate(c.db, fmt_date(today() - timedelta(days=days)), "USD", "EGP", D("48.5"), "MANUAL")


PAGES = ("/", "/plan", "/plan/recurring", "/plan/upcoming?day={day}")


@pytest.mark.parametrize("path", PAGES)
def test_the_phone_marks_the_amount_and_only_when_the_rate_is_old(bill, path):
    path = path.format(day=fmt_date(today() + timedelta(days=2)))
    rate(bill, 90)
    page = _phone(bill).get(path).text
    assert "485" in page and MARK in page and "1 USD = 48.5" in page
    rate(bill, 5)
    assert MARK not in _phone(bill).get(path).text


@pytest.mark.parametrize("path", ("/", "/plan", "/plan/upcoming?month={month}&day={day}", "/payday"))
def test_the_pc_marks_it_too(bill, path):
    rate(bill, 90)
    app = create_app(bill)
    mount_pc(app)
    due = fmt_date(today() + timedelta(days=2))
    page = TestClient(app, base_url="http://127.0.0.1").get(path.format(day=due, month=due[:7]))
    assert page.status_code == 200 and MARK in page.text


def test_a_currency_that_never_had_a_rate_still_asks_for_one(bill):
    assert "An exchange rate is missing" in _phone(bill).get("/").text
