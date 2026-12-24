"""One recorder for everything an investment needs: a split, capital paid back, units owned before tracking and a
certificate's interest go through the same workflow as a buy or a sale, and reach the ledger the same way."""
from decimal import Decimal as D

import pytest

from lightning.core.errors import ValidationError
from lightning.workflows import investment_entry as entry

DAY = "2026-09-10"


@pytest.fixture
def broker(c):
    account = c.account_flows.open_account("Broker", "BROKERAGE", "2026-09-01", "5000")
    share = c.assets.create_investment("Split share", "STOCK", "SPLT")
    c.investments.buy_total("2026-09-02", account.id, share.id, "100", "1000")
    return account, share


def record(c, account, share, action, **typed):
    values = {key: "" for key in entry.FIELDS} | {
        "date": DAY, "trade_action": action, "instrument_key": f"asset:{share.id}", "is_others": ""} | typed
    return entry.record(c, account, values)


def position(c, account, share):
    return next(h for h in c.investments.portfolio(DAY, account.id).open if h.asset_id == share.id)


def test_a_split_changes_the_units_and_leaves_cost_and_cash(c, broker):
    account, share = broker
    record(c, account, share, "bonus_or_split", units="200")
    held = position(c, account, share)
    assert (held.quantity, held.cost_basis) == (D("200"), D("1000"))
    assert c.reporting.account_balance(account.id, DAY) == D("4000")


def test_capital_paid_back_lowers_the_cost_and_brings_cash(c, broker):
    account, share = broker
    record(c, account, share, "return_of_capital", total="300")
    held = position(c, account, share)
    assert (held.quantity, held.cost_basis) == (D("100"), D("700"))
    assert c.reporting.account_balance(account.id, DAY) == D("4300")


def test_units_already_owned_take_no_cash(c, broker):
    account, _ = broker
    other = c.assets.create_investment("Old share", "STOCK", "OLDS")
    record(c, account, other, "holding", units="10", total="250")
    held = position(c, account, other)
    assert (held.quantity, held.cost_basis) == (D("10"), D("250"))
    assert c.reporting.account_balance(account.id, DAY) == D("4000")


@pytest.mark.parametrize("action,typed,field", [
    ("bonus_or_split", {}, "units"), ("return_of_capital", {"units": "5"}, "total"),
    ("holding", {"units": "5"}, "total"), ("holding", {"total": "5"}, "units")])
def test_a_missing_figure_names_its_field_and_saves_nothing(c, broker, action, typed, field):
    account, share = broker
    before = c.db.scalar("SELECT COUNT(*) FROM transactions")
    with pytest.raises(ValidationError) as refused:
        record(c, account, share, action, **typed)
    assert refused.value.field == field
    assert c.db.scalar("SELECT COUNT(*) FROM transactions") == before


def test_certificate_interest_is_money_in_and_answers_only_its_own_payout(c, setup):
    accounts, cats = setup
    certificate, _ = c.deposits.purchase(
        accounts["cd"].id, "Monthly", "2026-09-01", "2026-09-01", "2027-09-01", "30000", "24", "SIMPLE",
        "MONTHLY", "MONTHLY", accounts["cib"].id, accounts["cib"].id)
    due = c.deposit_receipts.expected_past(accounts["cd"].id)
    if len(due) < 2:
        pytest.fail(f"the pinned test day leaves {len(due)} past payouts")
    first = due[0]
    before = c.reporting.account_balance(accounts["cib"].id, first["event_date"])
    txn = entry.record_certificate_interest(c, certificate.terms.id, accounts["cib"].id, first["event_date"],
                                            first["expected"])
    assert c.reporting.account_balance(accounts["cib"].id, first["event_date"]) == before + first["expected"]
    assert txn.lines[0].category_id == cats["EXP.INVEST.INTEREST"].id
    received = [p["event_date"] for p in c.deposit_receipts.expected_past(accounts["cd"].id) if p["received"] > 0]
    assert received == [first["event_date"]]


def test_interest_into_another_account_is_kept_without_a_match(c, setup):
    accounts, _ = setup
    certificate, _ = c.deposits.purchase(
        accounts["cd"].id, "Monthly", "2026-09-01", "2026-09-01", "2027-09-01", "30000", "24", "SIMPLE",
        "MONTHLY", "MONTHLY", accounts["cib"].id, accounts["cib"].id)
    due = c.deposit_receipts.expected_past(accounts["cd"].id)[0]
    entry.record_certificate_interest(c, certificate.terms.id, accounts["wallet"].id, due["event_date"], "600")
    assert not any(p["received"] > 0 for p in c.deposit_receipts.expected_past(accounts["cd"].id))
