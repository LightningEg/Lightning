"""A name Lightning already holds (a bill, a broker, a bank) is never refused for looking like a saved payee: the screen
that records it has no payee box to answer in (2026-12-24)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from lightning.core.errors import ValidationError


@pytest.fixture
def household(c, setup):
    accounts, cats = setup
    food = cats["EXP.PERSONAL.FOOD"].id
    for name in ("Green Valley School", "Second Brokers", "National Savings Bank Cairo"):
        c.transactions.record_outflow("2026-10-01", accounts["cib"].id, "10", food, counterparty=name)
    return c, accounts, food


def test_a_bill_named_almost_like_a_payee_can_be_paid(household):
    c, accounts, food = household
    bill = c.planning.create(kind="BILL", name="Green Valley Schools", amount="500", frequency="MONTHLY",
                             start_date="2026-12-01", account_id=accounts["cib"].id, category_id=food)
    paid = c.planning.record_payment(bill, "2026-12-01", "2026-12-01", "500", None)
    assert c.transactions.get(paid).counterparty == "Green Valley Schools"
    with pytest.raises(ValidationError):  # a name typed by hand is still questioned
        c.transactions.record_outflow("2026-12-02", accounts["cib"].id, "5", food, counterparty="Green Valley Schoool")


def test_a_bill_named_with_marks_only_can_be_paid(household):
    c, accounts, food = household
    bill = c.planning.create(kind="BILL", name="***", amount="500", frequency="ONCE", start_date="2026-12-01",
                             account_id=accounts["cib"].id, category_id=food)
    assert c.planning.record_payment(bill, "2026-12-01", "2026-12-01", "500", None)


def test_a_broker_named_almost_like_a_payee_records_its_fee_and_interest(household):
    c, _, _ = household
    broker = c.account_flows.open_account("Second Broker", "BROKERAGE", "2026-09-01", "100")
    c.investments.broker_fee("2026-10-02", broker.id, "15")
    c.investments.broker_interest("2026-10-03", broker.id, "5")
    assert c.reporting.account_balance(broker.id) == Decimal("90")
