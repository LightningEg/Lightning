"""A broker's page (owner, 2026-12-31: "it breaks down what it holds"): every holding on its own row, its cash never under Other,
another person's units left out, the same page on the phone and the PC, and the register one tap away."""
from __future__ import annotations

import re
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.ui.pc import mount_pc
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import broker as screen
from lightning.ui.web import create_app

DAY = "2026-09-02"


@pytest.fixture
def thndr(c, setup, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-09-20")
    accounts, _ = setup
    c.transactions.record_transfer(DAY, accounts["cib"].id, accounts["thndr"].id, "5000")
    return accounts["thndr"]


def _hold(c, account, n, units="10"):
    for i in range(n):
        asset = c.assets.create_investment(f"Company {i}", "STOCK", f"CO{i}")
        c.investments.add_holding(account.id, asset.id, units, str(1000 * (i + 1)), DAY)
        yield asset


def _client(c, phone):
    app = create_app(c)
    (mount_phone if phone else mount_pc)(app)

    @app.middleware("http")
    async def surface(request, call_next):
        request.state.phone = phone
        return await call_next(request)

    return TestClient(app)


@pytest.mark.parametrize("phone", [True, False])
def test_the_page_names_what_it_holds_and_its_cash(c, thndr, phone):
    list(_hold(c, thndr, 2))
    html = _client(c, phone).get(f"/accounts/{thndr.id}").text
    rows = html[html.index("What it holds"):html.index('id="latest-heading"')]
    assert "CO0" in rows and "CO1" in rows and "Ready to invest" in rows and "Other" not in rows
    assert "investment-entry-form" not in html and "2 holdings and cash" in html
    assert f'href="/accounts/{thndr.id}?preset=all_time"' in html


def test_the_rows_and_the_cash_add_up_to_the_answer(c, thndr):
    list(_hold(c, thndr, 7))
    page = screen.build(c, thndr.id)
    assert len(page["rows"]) == 5 and len(page["more"]) == 2
    assert sum(r["value"] for r in page["rows"] + page["more"]) + page["cash"] == page["worth"]
    assert page["more_total"] == sum(r["value"] for r in page["more"]) and page["cash"] == c.reporting.account_balance(thndr.id, "2026-09-20")
    assert sum(r["said"] for r in page["rows"] + page["more"]) + page["cash_share"] == 100
    html = _client(c, True).get(f"/accounts/{thndr.id}").text
    assert re.search(r'class="rv-more"><summary class="rv-other"><span>Other · 2', html)


def test_units_held_for_someone_else_are_not_yours_here(c, thndr):
    asset = next(_hold(c, thndr, 1))
    dad = c.counterparties.ensure_person("Baba")
    c.investments.hand_over("2026-09-05", thndr.id, asset.id, D(4), dad)
    page = screen.build(c, thndr.id)
    assert page["rows"][0]["units"] == 6 and page["others"] > 0
    assert page["rows"][0]["value"] + page["cash"] == page["worth"]
    assert "/money-from-others" in _client(c, True).get(f"/accounts/{thndr.id}").text


@pytest.mark.parametrize("phone", [True, False])
def test_a_search_or_another_account_is_still_the_register(c, thndr, setup, phone):
    client = _client(c, phone)
    for path in (f"/accounts/{thndr.id}?preset=all_time", f"/accounts/{thndr.id}?q=x", f"/accounts/{setup[0]['cib'].id}"):
        answer = client.get(path)
        assert answer.status_code == 200 and "What it holds" not in answer.text


def test_a_value_nobody_can_know_is_not_shown_as_a_total(c, thndr, monkeypatch):
    monkeypatch.setattr(c.reporting, "cash_when_unvalued", lambda *_: D(1))
    assert not screen.leads(c, thndr.id, {})


def test_a_pocket_opens_its_broker_with_every_currency(c, thndr):
    c.accounts.add_pocket(thndr.id, "USD")
    pocket = c.accounts.pocket_for(thndr, "USD")
    page = screen.build(c, pocket.id)
    assert page["account"].id == thndr.id and [p["currency"] for p in page["pockets"]] == [thndr.currency, "USD"]
    assert "By currency" in _client(c, True).get(f"/accounts/{pocket.id}").text


def test_the_page_is_fully_arabic(c, thndr):
    list(_hold(c, thndr, 2))
    c.settings.set("locale", "ar")
    html = _client(c, True).get(f"/accounts/{thndr.id}").text
    for word in ("What it holds", "Ready to invest", "cash ready", "Cash in or out", "Everything in this account", "holdings and"):
        assert word not in html, word
