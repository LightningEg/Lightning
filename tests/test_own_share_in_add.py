"""Another person's units and cash in your broker's account: Add's Invest tab and Investments' brokers show your share alone."""
from __future__ import annotations

from decimal import Decimal as D

import pytest

from lightning.core.dates import today
from lightning.ui.phone.screens import add_invest, invest


@pytest.fixture
def shared(c):
    broker = c.account_flows.open_account("THNDR", "BROKERAGE", "2026-05-01", "50000", institution="THNDR")
    person = c.counterparties.create("Nadia")
    asset = c.assets.create_investment("Commercial International Bank", "STOCK", "COMI")
    c.investments.buy_total("2026-05-05", broker.id, asset.id, "120", "12000")
    c.investments.add_holding(broker.id, asset.id, "200", "18000", "2026-05-06", "", getattr(person, "id", person))
    c.assets.set_price(asset.id, "2026-05-07", "112.5")
    c.money_from_others.record("2026-05-08", "Nadia", broker.id, D("1000"))
    return broker


def test_add_shows_the_value_of_your_own_units(c, shared):
    rows = {row["short"]: row for row in add_invest.holdings(c) if not row["owner"]}
    assert (rows["COMI"]["units"], rows["COMI"]["value"]) == (120, D("13500"))
    assert rows["THNDR"]["value"] == sum(r["value"] for r in c.reporting.owned_brokerage_cash_by_account(today())) > 0


def test_a_broker_on_investments_is_worth_what_you_own_in_it(c, shared):
    row, = invest.brokers(c, today())
    assert row["value"] == row["cash"] + D("13500")


def test_cash_that_counts_as_spendable_still_shows_at_its_broker(c, shared):
    c.accounts.set_spendable(shared.id, True)
    row, = invest.brokers(c, today())
    assert row["cash"] > 0 and next(r for r in add_invest.holdings(c) if r["kind"] == "cash")["value"] == row["cash"]
