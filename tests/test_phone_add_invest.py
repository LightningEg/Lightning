"""Add's Invest tab (guideline C09.8, owner 2026-12-24: "start from what you own"): the list of holdings, the actions that
fit each, the search for what is not owned yet, and one save per action read back from the services."""
from __future__ import annotations

import re
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import add_invest
from lightning.ui.web import create_app

DAY = "2026-12-22"


@pytest.fixture
def phone(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-23")
    load_mohab_2026(c)
    app = create_app(c)
    mount_phone(app)

    @app.middleware("http")
    async def use_phone(request, call_next):
        request.state.phone = True
        return await call_next(request)

    return TestClient(app)


def _row(c, short):
    return next(r for r in add_invest.holdings(c) if r["short"] == short or r["name"] == short)


def _save(phone, key, happened, **fields):
    sheet = phone.get("/add/invest").text
    data = {name: re.search(rf'name="{name}" value="([^"]*)"', sheet).group(1) for name in ("__session", "submission")}
    return phone.post("/add/invest", data=data | {"holding": key, "happened": happened, "date": DAY, "return_to": "/money"} | fields)


def _count(c):
    return c.db.scalar("SELECT COUNT(*) FROM transactions")


def test_the_tab_opens_on_what_is_owned_with_the_actions_that_fit(phone, c):
    html = phone.get("/add/invest?return_to=/money").text
    assert "Which investment?" in html and "New investment" in html and "data-find" in html
    rows = add_invest.holdings(c)
    values = [r["value"] for r in rows if r["kind"] != "cash" and r["value"] is not None]
    assert values == sorted(values, reverse=True)                                    # biggest first, then each broker's cash
    assert _row(c, "COMI")["actions"] == ["buy", "sell", "dividend", "split"]
    certificate = next(r for r in rows if r["kind"] == "cert")
    assert certificate["actions"] == ["interest"] and [link["label"] for link in certificate["links"]] == ["Cash it in", "Buy another"]
    assert rows[-1]["kind"] == "cash" and rows[-1]["actions"] == ["fee", "cash_interest"]


def test_the_search_finds_what_is_not_owned_a_ticker_first(phone, c):
    found = phone.get("/add/invest/find", params={"q": "etel"}).json()["found"]
    assert found[0]["short"] == "ETEL" and found[0]["actions"] == ["buy", "own"]
    assert "COMI" not in [item["short"] for item in phone.get("/add/invest/find", params={"q": "com"}).json()["found"]]  # already owned
    assert phone.get("/add/invest/find", params={"q": " "}).json() == {"owned": [], "found": [], "new": None}


@pytest.mark.parametrize("happened, fields, change", [
    ("buy", {"amount": "900", "units": "10"}, 10), ("sell", {"amount": "900", "units": "10"}, -10), ("split", {"amount": "100"}, 100),
    ("dividend", {"amount": "300", "tax": "15"}, 0), ("capital", {"amount": "20"}, 0)])
def test_each_action_on_a_stock_is_recorded_as_itself(phone, c, happened, fields, change):
    before, count = _row(c, "COMI"), _count(c)
    if happened == "split":
        fields = {"amount": str(before["units"] + 100)}
    saved = _save(phone, before["key"], happened, **fields)
    assert saved.status_code == 200 and "Saved." in saved.text and saved.url.path == "/money"
    assert _count(c) == count + 1 and _row(c, "COMI")["units"] == before["units"] + change


def test_dividend_tax_is_taken_off_what_reaches_the_broker(phone, c):
    broker = _row(c, "COMI")["account_id"]
    cash = lambda: c.reporting.account_balance(broker, DAY)  # noqa: E731
    before = cash()
    _save(phone, _row(c, "COMI")["key"], "dividend", amount="300", tax="15")
    assert cash() - before == D("285")


def test_certificate_interest_lands_in_the_account_it_is_paid_into(phone, c):
    row = next(r for r in add_invest.holdings(c) if r["kind"] == "cert")
    before = c.reporting.account_balance(row["into"], DAY)
    _save(phone, row["key"], "interest", amount="1833.33", into_id=str(row["into"]))
    assert c.reporting.account_balance(row["into"], DAY) - before == D("1833.33")


def test_a_stock_not_owned_yet_is_bought_or_put_in_as_already_owned(phone, c):
    key = phone.get("/add/invest/find", params={"q": "etel"}).json()["found"][0]["key"]
    broker = next(r for r in add_invest.holdings(c) if r["kind"] == "cash")["account_id"]
    cash = c.reporting.account_balance(broker, DAY)
    assert _save(phone, key, "own", amount="700", units="10", broker_id=str(broker)).status_code == 200
    assert _row(c, "ETEL")["units"] == 10 and c.reporting.account_balance(broker, DAY) == cash    # no money moved
    assert "etel" not in [i["short"].casefold() for i in phone.get("/add/invest/find", params={"q": "etel"}).json()["found"]]


def test_the_broker_s_own_cash_takes_a_fee_and_interest(phone, c):
    row = max((r for r in add_invest.holdings(c) if r["kind"] == "cash" and r["currency"] == "EGP"), key=lambda r: r["value"])
    before = c.reporting.account_balance(row["account_id"], DAY)
    assert _save(phone, row["key"], "fee", amount="10").status_code == 200
    assert _save(phone, row["key"], "cash_interest", amount="25").status_code == 200
    assert c.reporting.account_balance(row["account_id"], DAY) - before == D("15")


def test_shares_move_to_another_broker(phone, c):
    held = _row(c, "COMI")
    other = next(b["id"] for b in add_invest.context(c, {})["brokers"] if b["id"] != held["account_id"])
    assert "move" in held["rare"]
    moved = _save(phone, held["key"], "move", amount="10", broker_id=str(other))
    assert moved.status_code == 200, re.findall(r'role="alert">(.*?)<', moved.text)
    units = {r["account_id"]: r["units"] for r in add_invest.holdings(c) if r["asset_id"] == held["asset_id"]}
    assert units == {held["account_id"]: held["units"] - 10, other: 10}


def test_what_is_missing_comes_back_with_everything_typed_and_saves_nothing(phone, c):
    key, count = _row(c, "COMI")["key"], _count(c)
    for happened, fields, said in [("buy", {"amount": "900"}, "Enter how many units."), ("buy", {"units": "3"}, "Enter the amount."),
                                   ("interest", {"amount": "5"}, "Choose what happened first.")]:
        refused = _save(phone, key, happened, notes="kept note", **fields)
        assert refused.status_code == 400 and said in refused.text and 'value="kept note"' in refused.text
    assert _save(phone, "asset:0@0", "buy", amount="5", units="1").status_code == 400
    assert _save(phone, key, "sell", amount="5", units="99999999").status_code == 400
    assert _count(c) == count


def test_a_resent_form_saves_once_and_a_return_outside_the_app_is_refused(phone, c):
    sheet, key, count = phone.get("/add/invest").text, _row(c, "COMI")["key"], _count(c)
    data = {name: re.search(rf'name="{name}" value="([^"]*)"', sheet).group(1) for name in ("__session", "submission")}
    data |= {"holding": key, "happened": "buy", "amount": "90", "units": "1", "date": DAY, "return_to": "//example.com"}
    first, second = (phone.post("/add/invest", data=data, follow_redirects=False) for _ in range(2))
    assert first.headers["location"].startswith("/home") and second.status_code == first.status_code
    assert _count(c) == count + 1


def test_a_category_typed_in_the_search_is_made_once(phone, c):
    token = re.search(r'name="__session" value="([^"]*)"', phone.get("/add/invest").text).group(1)
    made = phone.post("/add/category", data={"__session": token, "name": "Pottery", "kind": "out"}).json()
    assert c.categories.get(made["id"]).name == "Pottery" and made["movement"] == "OUTFLOW"
    income = phone.post("/add/category", data={"__session": token, "name": "Lessons", "kind": "in"}).json()
    assert income["movement"] == "INFLOW"
    assert phone.post("/add/category", data={"__session": token, "name": "  ", "kind": "out"}).status_code == 400


def test_the_tab_is_fully_arabic(phone, c):
    c.settings.set("locale", "ar")
    html = phone.get("/add/invest").text.split('data-add-sheet="invest"')[1].split("</section>")[0]
    for english in ("Which investment", "What happened", "New investment", "Search your", "Cash at the broker", "Choose<"):
        assert english not in html, english
