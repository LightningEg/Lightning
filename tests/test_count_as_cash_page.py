"""Count as cash (owner, 2026-12-31): one page with a switch for every account's cash and every investment. It keeps the
rules the account and the holding already have, moves Safe to spend, and never what you own."""
from __future__ import annotations

import html
import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from lightning.core.dates import fmt_date, today
from lightning.core.errors import ValidationError
from lightning.ui.pc import mount_pc
from lightning.ui.phone.screens import cash_choice, home
from lightning.ui.web import create_app
from tests.test_counts_as_cash import _fund
from tests.test_phone_transactions import _phone

PAGE = "/money/count-as-cash"


def _rows(screen):
    return {r.name: r for part in ("cash", "invested") for r in screen[part].rows + screen[part].more}


@pytest.fixture
def held(c):
    bank, broker, fund = _fund(c)
    c.assets.set_price(fund.id, fmt_date(today()), "120")
    return c, bank, broker, fund


def test_the_page_starts_from_todays_choices_and_agrees_with_home(held):
    c, _, broker, fund = held
    screen = cash_choice.build(c, {})
    rows = _rows(screen)
    assert rows["Bank"].on and not rows["Broker"].on and not rows[fund.short_name].on
    assert rows["Broker"].value == Decimal("10000") and rows[fund.short_name].value == Decimal("12000")
    assert screen["total"] == c.position.at(today()).spendable_cash == screen["cash"].counted + screen["invested"].counted
    c.assets.set_holding_cash_percent(broker.id, fund.id, fmt_date(today()), "50")   # a share chosen on the holding shows as it is
    row = _rows(cash_choice.build(c, {}))[fund.short_name]
    assert row.on and row.counted == Decimal("6000") and row.words == {"amt": Decimal("6000")}


def test_a_switch_moves_safe_to_spend_and_nothing_you_own(held):
    c, _, broker, fund = held
    for key, worth in ((f"account:{broker.id}", Decimal("10000")), (f"holding:{broker.id}:{fund.id}", Decimal("12000"))):
        before = c.position.at(today())
        was = cash_choice.switch(c, key, True)
        after = c.position.at(today())
        assert after.spendable_cash - was["cash"] == worth and after.free_cash - before.free_cash == worth
        assert (after.net_worth, after.what_you_own, after.holdings_value) == (before.net_worth, before.what_you_own, before.holdings_value)
        screen = cash_choice.build(c, {"changed": key} | {k: str(v) for k, v in was.items()})
        assert screen["changed"].key == key and screen["moved"] == worth
        assert screen["safe"] - screen["safe_before"] == worth
        cash_choice.switch(c, key, False)
        assert c.position.at(today()).free_cash == before.free_cash
    assert c.accounts.get(broker.id).spendable is None   # back to the default: no override is kept


def test_what_cannot_be_counted_is_refused(held):
    c, _, broker, _ = held
    for key in ("", "account", "account:x", "holding:1", f"holding:{broker.id}:999", "other:1"):
        with pytest.raises(ValidationError):
            cash_choice.switch(c, key, True)


def test_what_counts_is_never_hidden_under_more(held):
    c, _, broker, fund = held
    for n in range(6):
        big = c.assets.create_investment(f"Stock {n}", "STOCK", f"STK{n}")
        c.investments.buy("2026-09-10", broker.id, big.id, "10", "100")
    key = f"holding:{broker.id}:{fund.id}"
    cash_choice.switch(c, key, True)
    group = cash_choice.build(c, {})["invested"]
    assert len(group.rows) == cash_choice.SHOWN and group.rows[0].key == key and len(group.more) == 2


@pytest.mark.parametrize("surface", ("phone", "pc"))
@pytest.mark.parametrize("locale", ("en", "ar"))
def test_the_page_opens_from_money_and_saves(held, monkeypatch, surface, locale):
    c, _, broker, fund = held
    c.settings.set("locale", locale)
    monkeypatch.setattr(home, "_first_run", lambda *_: False)   # its first day has no Safe to spend yet
    if surface == "phone":
        web = _phone(c)
    else:
        app = create_app(c)
        mount_pc(app)
        web = TestClient(app)
    assert f'href="{PAGE}"' in web.get("/money").text and f'href="{PAGE}"' in web.get("/").text
    page = web.get(PAGE)
    assert page.status_code == 200 and page.text.count("data-autosubmit") == 3
    session = re.search(r'name="__session" value="([^"]*)"', page.text).group(1)
    done = web.post("/accounts/count-as-cash", data={"__session": session, "key": f"holding:{broker.id}:{fund.id}", "on": ["no", "yes"]}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"].startswith(PAGE + "?changed=")
    assert c.position.at(today()).counted_as_cash == Decimal("12000")
    assert "<s>" in html.unescape(web.get(done.headers["location"]).text)   # Safe to spend, as it was
    bad = web.post("/accounts/count-as-cash", data={"__session": session, "key": "nonsense", "on": "yes"}, follow_redirects=False)
    assert bad.headers["location"].startswith(PAGE + "?msg=")
