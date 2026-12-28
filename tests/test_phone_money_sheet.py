"""3AY10 (owner picks 2026-11-11): Money's Net worth sheet holds its parts, then US dollars and
21K gold as two rows (its 12-month line sits under the hero, once); an account's page asks first whether the bank agrees; the older phone Overview is gone."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app, templates


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-11")
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    app = create_app(c)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    yield TestClient(as_phone)
    c.db.close()


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))


def test_the_net_worth_sheet_has_its_parts_then_dollars_and_gold_and_the_line_shows_once(phone):
    html = phone.get("/money").text
    assert html.count('class="rv-plot"') == 1
    sheet = html.split('id="trend-heading"', 1)[1].split("</section>", 1)[0]
    assert "How it adds up" in sheet and "phone-working" in sheet   # one tap behind the line (V2)
    units = re.findall(r'<span>(In [^<]+)<small>', sheet)
    assert units == ["In US dollars", "In grams of 21K gold"]


def test_an_account_asks_the_bank_first_and_yes_closes_the_question(phone):
    html = phone.get("/accounts/1").text
    asked = re.search(r'Does CIB say ([\d,.]+)\?', _text(html))   # IV-11AL3: one line; pounds need no "EGP"
    balance = re.search(r'name="balance" value="([^"]+)"', html).group(1)
    assert asked and 'href="/accounts/1/reconcile?date=2026-11-11"' in html   # Fix it opens Adjust balance
    done = phone.post("/accounts/1/reconcile/close", data={"date": "2026-11-11", "balance": balance,
                                                             "return_to": "/accounts/1"}, follow_redirects=False)
    assert done.headers["location"].startswith("/accounts/1?")
    assert "bank-check" in html and "bank-check" not in phone.get("/accounts/1").text


def test_the_older_phone_overview_is_gone():
    names = set(templates.env.list_templates())
    assert "phone/dashboard/fold.html" not in names
    source = (templates.env.loader.get_source(templates.env, "phone/dashboard/index.html")[0])
    assert source.strip().endswith('{% extends "phone/home.html" %}')   # the address is Home


def test_money_s_parts_add_up_to_net_worth(phone, tmp_path):
    """V2 (owner, 2026-12-23): Net worth first, then Cash and banks, Invested, Also yours and You owe, in that order."""
    from datetime import date
    html = phone.get("/money").text
    order = ['data-fig="net_worth"', 'id="cash-heading"', 'id="invested-heading"', 'id="also-heading"', 'id="owe-heading"', 'id="trend-heading"']
    assert [html.index(mark) for mark in order] == sorted(html.index(mark) for mark in order)
    c = build(tmp_path / "ladder.db")
    load_mohab_2026(c)
    position = c.position.at(date(2026, 11, 11))
    own, net = position.money_workings
    assert own.adds_up and own.total == position.what_you_own and net.adds_up and net.total == position.net_worth
    assert position.what_you_own - position.what_you_owe == position.net_worth


def test_accounts_open_in_money_s_own_groups_and_add_up(tmp_path):
    """Owner, 2026-12-28: Cash and banks opened a page led by another total. Its first group is now Money's figure."""
    from datetime import date
    from lightning.ui.phone.screens import money
    c = build(tmp_path / "groups.db")
    load_mohab_2026(c)
    day = date(2026, 10, 4)
    screen, page = money.build(c, day), money.accounts_page(c, day)
    groups = {g.key: g for g in page.groups}
    assert [g.key for g in page.groups] == ["cash", "investing", "also", "owe"]
    assert groups["cash"].total == screen.cash.total
    assert all(sum(r.value for r in g.rows + g.more) == g.total for g in page.groups)
    owned = sum(g.total for g in page.groups if g.key != "owe") - groups["owe"].total
    assert owned + page.held_for_others == page.total
    assert {r.name for g in page.groups for r in g.rows + g.more} == {r.name for r in page.rows}
    owe = money.owe_page(c, day)
    assert owe.total == screen.owe.total == sum(value for _, value in owe.parts)


def test_an_account_opens_on_its_last_five_and_keeps_the_rest_one_tap_away(tmp_path):
    from tests.test_phone_capture import _phone
    c = build(tmp_path / "five.db")
    load_mohab_2026(c)
    phone = _phone(c)
    cib = next(a for a in c.accounts.list() if a.name == "CIB Payroll").id
    short, whole = phone.get(f"/accounts/{cib}").text, phone.get(f"/accounts/{cib}?preset=all_time").text
    assert short.count('class="phone-txn"') == 5 and "phone-reg-chips" not in short
    assert f'href="/accounts/{cib}?preset=all_time#all-payments"' in short
    assert whole.count('class="phone-txn"') > 5 and 'id="all-payments"' in whole and "phone-reg-chips" in whole
    certificate = next(a for a in c.accounts.list() if a.account_type.value == "DEPOSIT").id
    page = phone.get(f"/accounts/{certificate}").text
    assert "22%" in page and "Next interest" in page and "You put in" in page
    owe = phone.get("/plan/loans?return_to=/money").text
    assert 'data-fig="what_you_owe"' in owe and "is not in this" not in owe
