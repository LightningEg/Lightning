"""Clouds (FUND.CLOUD): several at one broker, each a holding whose interest is more units at the same price. That price never
ages, so nothing asks for a new one, and Add's Invest tab tells them apart."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from lightning.ui.phone.screens import add_invest


@pytest.fixture
def clouds(c):
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-05-01", "10000", institution="THNDR")
    found = {name: c.assets.create_investment(name, "FUND.CLOUD") for name in ("Cloud Travel", "Cloud Emergency")}
    fund = found["Money fund"] = c.assets.create_investment("Money fund", "FUND.MONEY_MARKET")
    for asset in found.values():
        c.investments.buy_total("2026-05-05", broker.id, asset.id, "1000", "1000")
    return broker, found, fund


def test_a_cloud_price_is_never_out_of_date_and_a_fund_price_is(c, clouds):
    assert [row["name"] for row in c.reporting.stale_prices("2026-09-30")] == ["Money fund"]


def test_a_month_end_asks_for_the_fund_price_alone_and_values_the_cloud(c, clouds):
    broker, found, _ = clouds
    assert not c.reevaluations.has_price(found["Money fund"].id, "2026-08-31")
    assert c.reevaluations.has_price(found["Cloud Travel"].id, "2026-08-31")
    c.investments.bonus_or_split("2026-08-10", broker.id, found["Cloud Travel"].id, "1010.50")
    c.reevaluations.process_date("2026-08-31", "MONTH_END")
    assert {row["asset_name"] for row in c.reevaluations.pending_prices()} == {"Money fund"}


def test_each_cloud_has_its_own_name_in_add(c, clouds):
    names = {row["short"] for row in add_invest.holdings(c)}
    assert {"Cloud Travel", "Cloud Emergency", "Money fund"} <= names


def test_a_traded_fund_and_a_share_keep_the_ticker_alone(c):
    shorts = {name: add_invest._symbol(c.assets.create_investment(name, kind, code, mic=mic, currency=money), kind)
              for name, kind, code, mic, money in (("Vanguard S&P 500", "FUND.EQUITY", "VOO", "ARCX", "USD"),
                                                   ("Commercial International Bank", "STOCK", "COMI", "", ""),
                                                   ("Azimut Gold", "FUND.GOLD", "AZG", "", ""))}
    assert shorts == {"Vanguard S&P 500": "VOO", "Commercial International Bank": "COMI", "Azimut Gold": "AZG"}


def test_interest_as_more_units_is_a_gain_and_no_income(c, clouds):
    broker, found, _ = clouds
    before = c.reporting.cash_flow("2026-09-01", "2026-09-30").inflows
    c.investments.bonus_or_split("2026-09-20", broker.id, found["Cloud Travel"].id, "1010.50")
    held = next(p for p in c.investments.portfolio("2026-09-30").positions if p.asset_id == found["Cloud Travel"].id)
    assert held.unrealized == D("10.50") and c.reporting.cash_flow("2026-09-01", "2026-09-30").inflows == before


def test_a_cloud_owned_before_lightning_grows_too(c, clouds):
    broker, *_ = clouds
    old = c.assets.create_investment("Cloud Home", "FUND.CLOUD")
    c.investments.add_holding(broker.id, old.id, "500", "500", "2026-05-02")
    c.investments.bonus_or_split("2026-09-20", broker.id, old.id, "520")
    held = next(p for p in c.investments.portfolio("2026-09-30").positions if p.asset_id == old.id)
    assert (held.value, held.unrealized) == (D("520"), D("20"))
    assert c.reevaluations.has_price(old.id, "2026-08-31")


def test_prices_online_are_never_asked_for_a_cloud(c, clouds):
    from datetime import date
    from lightning.workflows import live_prices
    work = live_prices.plan(c, date(2026, 9, 30))
    assert [want.name for want in work.wants + work.unlinked] == ["Money fund"] and not work.unknown
