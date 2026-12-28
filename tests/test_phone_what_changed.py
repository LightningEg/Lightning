"""What changed on the phone (owner, 2026-12-26: "Should be its own page with charts not a block of text"): one period, the
parts add up to the gain, the start becomes the end, and money moved in or out is never called a gain."""
from __future__ import annotations

import html as html_lib
import re
from datetime import date
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from lightning.accounts.domain import AccountType
from lightning.bootstrap import build
from lightning.investments.report import gain_on_invested, ranked_with_other, start_to_end
from lightning.samples import load_mohab_2026
from lightning.ui import river
from lightning.ui.phone.router import mount_phone
from lightning.ui.phone.screens import changed as screen
from lightning.ui.web import create_app
from tests.test_fewer_taps import _as_phone

SEPTEMBER = {"period": "month", "month": "2026-09"}


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
        patch.setenv("LIGHTNING_TODAY", "2026-10-04")
        c = build(tmp_path_factory.mktemp("changed") / "t.db")
        load_mohab_2026(c)
        app = create_app(c)
        mount_phone(app)
        client = TestClient(_as_phone(app))
        client.services = c
        yield client
        c.db.close()


def _text(page: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", page)))


@pytest.mark.parametrize("query", [SEPTEMBER, {"period": "all"}, {"period": "month", "month": "2026-01"}])
def test_every_card_adds_up_for_the_same_period(sample, query):
    s = screen.build(sample.services, query)
    assert s["state"] == "moved"
    assert abs(sum(r["amount"] for r in s["why"]["rows"]) - s["result"]) < 1
    assert abs(sum(r["amount"] for r in s["which"]["rows"]) + (s["rest"] or 0) - s["result"]) < 1
    lines = s["lines"]
    assert abs(lines["start"] + sum(r["amount"] for r in lines["rows"]) - lines["end"]) < 2
    assert len(s["which"]["rows"]) <= 5


def test_money_you_moved_is_not_a_gain(sample):
    s = screen.build(sample.services, SEPTEMBER)
    assert (s["added"], s["withdrawn"]) == (0, 0)   # the savings circle's instalment and payout are not investing
    by_key = {r["key"]: r["amount"] for r in s["lines"]["rows"]}
    assert by_key["result"] == s["result"] and by_key["out"] == -s["paid_out"] == D("-1833.33")   # the interest went to the bank
    assert next(r["name"] for r in s["lines"]["rows"] if r["key"] == "out") == "Interest paid to your bank"
    bought = screen.build(sample.services, {"period": "month", "month": "2026-01"})
    assert bought["added"] == 100000   # the certificate


def test_it_measures_only_what_is_invested(sample):
    """A flat and a savings circle made September read 1.6% on 766,943 (owner, 2026-12-28)."""
    c = sample.services
    s = screen.build(c, SEPTEMBER)
    assert round(s["share"], 1) == D("3.4")
    position = c.position.at(date(2026, 9, 30))
    cash = sum(r["value"] for r in c.reporting.owned_cash_kept_apart_by_account(date(2026, 9, 30))
               if c.accounts.get(r["id"]).account_type == AccountType.BROKERAGE)
    assert s["lines"]["end"] == position.invested + cash
    flows = sample.get("/investments/report-detail", params={"kind": "flows", "from": "2026-01-01", "to": "2026-09-30", "only": "invested"}).text
    assert "Gam'eya" not in html_lib.unescape(flows)


def test_a_priced_car_is_not_an_investment_result(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-04")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    before = screen.build(c, SEPTEMBER)
    home = c.accounts.create("Garage", "OTHER_ASSET", "2026-01-01").id
    car = c.assets.create_investment("Car", "OTHER", symbol="CAR").id
    c.investments.add_holding(home, car, "1", "300000", "2026-08-01")
    c.assets.set_price(car, "2026-08-31", "300000")
    c.assets.set_price(car, "2026-09-30", "250000")
    after = screen.build(c, SEPTEMBER)
    assert (after["result"], after["lines"]["start"], after["lines"]["end"]) == (before["result"], before["lines"]["start"], before["lines"]["end"])
    app = create_app(c)
    mount_phone(app)
    assert "+12,357 in September" in _text(TestClient(_as_phone(app)).get("/investments", params=SEPTEMBER).text)
    c.db.close()


def test_the_page_shows_three_charts_and_the_rest_behind_other(sample):
    page = sample.get("/investments/changed", params=SEPTEMBER).text
    text = _text(page)
    assert "You gained" in text and "+12,357" in text and "more on what you had invested" in text
    assert re.findall(r'data-card="(\w+)-heading"', page) == ["why", "which", "lines"]
    assert "Other · 4" in text and "Money you moved" not in text
    assert "It is not advice on what to buy or sell" in html_lib.unescape(page)
    everything = _text(sample.get("/investments/changed/list", params={**SEPTEMBER, "part": "all"}).text)
    assert "Azimut money market fund" in everything and "+12,357" in everything


def test_every_row_opens_what_is_behind_it(sample):
    page = sample.get("/investments/changed", params=SEPTEMBER).text
    links = {html_lib.unescape(href) for href in re.findall(r'<a class="(?:rv-mv|rv-other)[^"]*" href="([^"]+)"', page)}
    assert any("part=price" in link for link in links) and any("kind=dividends" in link for link in links)
    for link in links:
        assert sample.get(link, follow_redirects=False).status_code == 200, link
    assert sample.get("/investments/changed/list?part=nothing", follow_redirects=False).headers["location"].endswith("/investments/changed")


def test_investments_links_to_the_same_period(sample):
    page = html_lib.unescape(sample.get("/investments", params=SEPTEMBER).text)
    assert 'href="/investments/changed?period=month&month=2026-09"' in page
    assert 'action="/investments/changed"' in sample.get("/investments/changed", params=SEPTEMBER).text   # its own month stepper


def _report(**more):
    return {"result": D(-50), "new_money": D(100), "withdrawn": D(30), "opening_adjustments": D(0), "recon_opening": D(1000),
            "recon_closing": D(1010), "recon_result": D(-50), "recon_paid_out": D(10), "recon_cash_revaluation": D(0),
            "recon_difference": D(0), **more}


def test_start_to_end_and_the_share_in_a_losing_month():
    lines = start_to_end(_report())
    assert [(r["key"], r["amount"]) for r in lines] == [("start", 1000), ("added", 100), ("out", -40), ("result", -50), ("end", 1010)]
    assert round(gain_on_invested(_report()), 2) == D("-4.55")   # of 1,100; what was taken out is not taken off
    assert start_to_end(_report(recon_difference=None)) == []


def test_a_missing_price_says_what_to_add(sample, monkeypatch):
    real = screen.investment_period

    def without_a_price(*args):
        report = real(*args)
        report.update(result=None, unrealized_change=None, value=None, missing=[{"asset": "COMI", "reason": "Missing confirmed market price"}])
        return report

    monkeypatch.setattr(screen, "investment_period", without_a_price)
    page = sample.get("/investments/changed", params=SEPTEMBER)
    text = _text(page.text)
    assert page.status_code == 200 and "A price is missing" in text and "Add the missing prices" in text
    assert "You gained" not in text


def test_a_month_before_any_investment_invites_the_first(sample):
    text = _text(sample.get("/investments/changed", params={"period": "month", "month": "2024-10"}).text)
    assert "Add investment" in text and "You gained" not in text


def test_bars_stay_inside_and_share_one_zero():
    rows, rest = ranked_with_other([{"amount": D(n)} for n in (1, -9, 3, -4, 5, 2, -7)])
    assert [r["amount"] for r in rows] == [-9, -7, 5, -4, 3] and rest == 3
    assert ranked_with_other(rows) == (rows, None)
    apart = river.spans([D(30), D(-10)])
    assert apart == {"zero": "25", "two_way": True, "bars": [{"x": "25", "w": "75"}, {"x": "0", "w": "25"}]}
    falls = river.spans([D(60), D(40), D(-100)], running=True)
    assert falls["bars"] == [{"x": "0", "w": "60"}, {"x": "60", "w": "40"}, {"x": "0", "w": "100"}] and not falls["two_way"]
    assert river.spans([D(0)])["bars"] == [{"x": "0", "w": "0"}]


def test_prices_shows_five_then_other_and_opens_the_one_you_came_for(sample):
    c = sample.services
    page = sample.get("/investments/prices").text
    first, rest = page.split('class="phone-price-form"', 1)[1].split('<details class="rv-more"', 1)
    assert first.count('class="rv-row') == 5 and "QQQM" in first and "Other · 7" in _text(rest)
    assert "Set at purchase" not in first and _text(rest).count("Set at purchase") == 1   # the certificate, last, has no price to type
    for asset in c.investments.in_use():
        if asset.code == "STK:FWRY":
            opened = sample.get("/investments/prices", params={"asset": asset.id}).text
            assert f'id="asset-{asset.id}" open' in opened and '<details class="rv-more" open' in opened


def test_invest_says_where_the_money_goes_first(sample):
    text = _text(sample.get("/investments/planner", params={"amount": "3000"}).text.split("<main", 1)[1])
    assert text.index("Put into High risk") < text.index("Low and Medium already have enough.") < text.index("How much") < text.index("Your levels")


def test_one_investment_compares_its_worth_with_what_you_paid(sample):
    page = sample.get("/investments/holding/15", params={"account": "7"}).text
    text = _text(page.split("<main", 1)[1])
    assert ">QQQM<" in page and "You paid 88,868" in text and "+13,218" in text and "is-dots" in page
    assert text.index("Sell") < text.index("What you gained") < text.index("Trades and payouts")
