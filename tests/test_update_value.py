"""Selling with the units in sight and "Update value" (owner, 2026-12-30), on made-up holdings: yours and another person's."""
from __future__ import annotations

import re
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import fmt_date, today
from lightning.core.errors import ValidationError
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import add_invest
from lightning.ui.web import create_app
from lightning.workflows import investment_value

DAY = "2026-05-20"


@pytest.fixture
def held(c):
    c.broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-05-01", "90000", institution="THNDR").id
    person = c.counterparties.create("Nadia")
    c.nadia = getattr(person, "id", person)
    for name, kind, symbol, units, paid in (("Cloud Travel", "FUND.CLOUD", "CLOUD-TRAVEL", "10000", "10000"),
                                            ("Azimut Gold", "FUND.GOLD", "AZG", "300", "6000"), ("Commercial Bank", "STOCK", "COMI", "120", "12000")):
        asset = c.assets.create_investment(name, kind, symbol)
        c.investments.buy_total("2026-05-05", c.broker, asset.id, units, paid)
        setattr(c, symbol.split("-")[-1].lower(), asset.id)
    c.investments.add_holding(c.broker, c.comi, "200", "18000", "2026-05-06", "", c.nadia)
    c.assets.set_price(c.azg, "2026-05-07", "20")
    c.assets.set_price(c.comi, "2026-05-07", "110")
    return c


@pytest.fixture
def phone(held):
    app = create_app(held)
    mount_phone(app)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)
    return TestClient(app)


def _row(c, name, owner=""):
    return next(r for r in add_invest.holdings(c) if name in (r["short"], r["name"]) and r["owner"] == owner)


def _save(phone, key, happened, **fields):
    sheet = phone.get("/add/invest").text
    data = {name: re.search(rf'name="{name}" value="([^"]*)"', sheet).group(1) for name in ("__session", "submission")}
    return phone.post("/add/invest", data=data | {"holding": key, "happened": happened, "date": DAY, "return_to": "/money"} | fields)


def _facts(c):
    day = fmt_date(today())
    income = c.db.scalar("SELECT COUNT(*) FROM ledger_entries WHERE effect IN ('INFLOW','OUTFLOW')")
    return c.reporting.account_balance(c.broker, day), income


def _preview(c, key, happened, **fields):
    return add_invest.preview(c, dict.fromkeys(add_invest.FIELDS, "") | {"holding": key, "happened": happened, "date": DAY} | fields)


def test_a_cloud_grows_by_the_difference_and_nothing_else_moves(phone, held):
    before, row = _facts(held), _row(held, "Cloud Travel")
    assert row["actions"][0] == "value" and "split" not in (*row["actions"], *row["rare"])
    assert _preview(held, row["key"], "value", amount="10120") | {"units": ""} == {
        "was": "10,000", "label": "Gain", "change": "+120", "tone": "good", "warn": "", "units": ""}
    assert _save(phone, row["key"], "value", amount="10120").status_code == 200
    position = next(p for p in held.investments.portfolio().open if p.asset_id == held.travel)
    assert (position.quantity, position.cost_basis, position.unrealized) == (D("10120"), D("10000"), D("120"))
    assert _facts(held) == before


def test_a_fund_takes_the_price_that_makes_it_worth_the_total(phone, held):
    before, key = _facts(held), _row(held, "AZG")["key"]
    assert _save(phone, key, "value", amount="6600").status_code == 200
    assert held.reporting.value_of(held.azg, D(300), DAY).value == D("6600") and _row(held, "AZG")["units"] == 300
    assert _save(phone, key, "value", amount="7000", units="350").status_code == 200           # more units came, at no cost
    row = next(p for p in held.investments.portfolio().open if p.asset_id == held.azg)
    assert (row.quantity, row.cost_basis, row.value) == (350, D("6000"), D("7000")) and _facts(held) == before


def test_a_fall_is_questioned_and_nonsense_is_refused(phone, held):
    cloud, fund = _row(held, "Cloud Travel")["key"], _row(held, "AZG")["key"]
    assert _preview(held, cloud, "value", amount="3500")["warn"] == "That is 6,500 less. Took money out? Record a sale."
    assert _preview(held, fund, "value", amount="5900")["warn"] == ""                            # an ordinary bad day
    assert _preview(held, fund, "value", amount="3000")["warn"]
    for key, fields in ((cloud, {"amount": "10000"}), (cloud, {"amount": "0"}), (fund, {"amount": "6000", "units": "10"})):
        assert _save(phone, key, "value", **fields).status_code == 400, fields
    with pytest.raises(ValidationError):
        investment_value.work_out(held, held.broker, held.azg, "2026-05-02", "100")             # before it was bought
    assert _row(held, "Cloud Travel")["units"] == 10000


def test_the_same_form_sent_twice_is_saved_once(phone, held):
    sheet = phone.get("/add/invest").text
    data = {name: re.search(rf'name="{name}" value="([^"]*)"', sheet).group(1) for name in ("__session", "submission")}
    data |= {"holding": _row(held, "Cloud Travel")["key"], "happened": "value", "date": DAY, "return_to": "/money", "amount": "10050"}
    count = lambda: held.db.scalar("SELECT COUNT(*) FROM transactions")  # noqa: E731
    first = count()
    assert phone.post("/add/invest", data=data).status_code == phone.post("/add/invest", data=data).status_code == 200
    assert count() == first + 1


def test_a_sale_says_what_is_held_and_left_and_never_goes_over(phone, held):
    mine, theirs = _row(held, "COMI")["key"], _row(held, "COMI", "Nadia")["key"]
    assert _preview(held, mine, "sell", units="50").items() >= {"line": "You hold 120", "left": "70 left", "over": False, "all": "120"}.items()
    assert _preview(held, theirs, "sell", units="50")["line"] == "Nadia holds 200"
    assert _preview(held, mine, "sell", units="121")["over"] is True
    assert _save(phone, mine, "sell", amount="9000", units="121").status_code == 400
    assert _save(phone, theirs, "sell", amount="5500", units="50").status_code == 200
    assert (_row(held, "COMI")["units"], _row(held, "COMI", "Nadia")["units"]) == (120, 150)


def test_the_list_starts_with_cash_and_ends_with_other_peoples_units(held):
    rows = add_invest.holdings(held)
    assert rows[0]["kind"] == "cash" and rows[0]["value"] > 0
    assert (rows[-1]["short"], rows[-1]["owner"], rows[-1]["units"], rows[-1]["value"]) == ("COMI", "Nadia", 200, D("22000"))


def test_a_clouds_page_leads_with_update_value_and_its_buttons_open_add_on_it(phone, held):
    html = phone.get(f"/investments/holding/{held.travel}?account={held.broker}").text
    pills = re.search(r'<div class="rv-pills">(.*?)</div>', html, re.S).group(1)
    assert re.findall(r"<span>([^<]+)</span>", pills) == ["Update value", "Buy more", "Sell"]
    sell = re.findall(r'href="([^"]+)"', pills)[2].replace("&amp;", "&")
    sheet = phone.get(sell).text
    assert f'name="holding" value="asset:{held.travel}@{held.broker}"' in sheet and 'name="happened" value="sell"' in sheet
